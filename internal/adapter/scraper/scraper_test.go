package scraper_test

import (
	"bytes"
	"compress/gzip"
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/scraper"
	"github.com/ogas1024/anitrace/internal/domain"
)

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(r *http.Request) (*http.Response, error) {
	return f(r)
}

func newMockClient(t *testing.T, fn roundTripFunc) *scraper.Client {
	t.Helper()
	httpClient := &http.Client{
		Transport: fn,
		Timeout:   scraper.DefaultRequestTimeout,
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}
	c, err := scraper.NewClient(scraper.Options{HTTPClient: httpClient})
	if err != nil {
		t.Fatalf("NewClient() error = %v", err)
	}
	return c
}

func TestResolveTargetSupportedAndRejectedURLs(t *testing.T) {
	t.Parallel()

	const mikanID = "0123456789abcdef0123456789abcdef01234567"

	validCases := []struct {
		raw           string
		wantSite      string
		wantCanonical string
	}{
		{
			raw:           "https://dmhy.org/topics/view/727597_LoliHouse_Grand_Blue_S3_-_12_WebRip_1080p_HEVC-10bit_AAC_END.html",
			wantSite:      "dmhy",
			wantCanonical: "https://dmhy.org/topics/view/727597_LoliHouse_Grand_Blue_S3_-_12_WebRip_1080p_HEVC-10bit_AAC_END.html",
		},
		{
			raw:           "http://share.dmhy.org/topics/view/727597.html",
			wantSite:      "dmhy",
			wantCanonical: "https://dmhy.org/topics/view/727597.html",
		},
		{
			raw:           "https://www.dmhy.org:443/topics/view/123.html",
			wantSite:      "dmhy",
			wantCanonical: "https://dmhy.org/topics/view/123.html",
		},
		{
			raw:           "https://mikanani.me/Home/Episode/" + mikanID,
			wantSite:      "mikan",
			wantCanonical: "https://mikanani.me/Home/Episode/" + mikanID,
		},
		{
			raw:           "http://mikanime.tv/home/episode/" + strings.ToUpper(mikanID),
			wantSite:      "mikan",
			wantCanonical: "https://mikanani.me/Home/Episode/" + mikanID,
		},
		{
			raw:           "https://nyaa.si/view/1842319",
			wantSite:      "nyaa",
			wantCanonical: "https://nyaa.si/view/1842319",
		},
		{
			raw:           "http://www.nyaa.si/view/999",
			wantSite:      "nyaa",
			wantCanonical: "https://nyaa.si/view/999",
		},
	}

	for _, tc := range validCases {
		site, canonical, err := scraper.ResolveTarget(tc.raw)
		if err != nil {
			t.Fatalf("ResolveTarget(%q) unexpected error: %v", tc.raw, err)
		}
		if site != tc.wantSite || canonical != tc.wantCanonical {
			t.Fatalf("ResolveTarget(%q) = (%q, %q), want (%q, %q)", tc.raw, site, canonical, tc.wantSite, tc.wantCanonical)
		}
	}

	unsupportedCases := []string{
		"https://evil.example/topics/view/123.html",
		"https://dmhy.org.evil.example/topics/view/123.html",
		"https://nyaa.si.evil.example/view/123",
		"https://future.example/releases/1",
		"http://127.0.0.1/private",
	}
	for _, raw := range unsupportedCases {
		_, _, err := scraper.ResolveTarget(raw)
		if !errors.Is(err, domain.ErrSourceUnsupported) {
			t.Fatalf("ResolveTarget(%q) err = %v, want ErrSourceUnsupported", raw, err)
		}
	}

	validationErrorCases := []string{
		"",
		"   ",
		"https://user@dmhy.org/topics/view/123.html",
		"https://dmhy.org:8443/topics/view/123.html",
		"https://dmhy.org/topics/view/123.html?redirect=http://127.0.0.1",
		"https://dmhy.org/topics/view/123.html#extra",
		"https://dmhy.org/topics/view/%2e%2e/123.html",
		"https://dmhy.org/topics/view/123.html/../../private",
		"https://dmhy.org/topics/view/123.html\n",
		"https://dmhy.org/topics/list/",
		"https://dmhy.org/topics/view/0.html",
		"https://mikanani.me/Home/Bangumi/227",
		"https://mikanani.me/Home/Episode/synthetic",
		"https://mikanani.me/Home/Episode/" + mikanID + "?foo=bar",
		"https://mikanani.me/Home/Episode/" + mikanID + "#release",
		"https://user@mikanani.me/Home/Episode/" + mikanID,
		"https://mikanani.me:8443/Home/Episode/" + mikanID,
		"https://mikanani.me/Home/Episode/%2e%2e/" + mikanID,
		"https://nyaa.si/",
		"https://nyaa.si/view/0",
		"https://nyaa.si/view/abc",
		"https://nyaa.si/view/123/torrent",
		"https://nyaa.si/view/123?tab=comments",
		"https://nyaa.si/view/123#comments",
		"https://user@nyaa.si/view/123",
		"https://nyaa.si:8443/view/123",
		"ftp://nyaa.si/view/123",
	}
	for _, raw := range validationErrorCases {
		_, _, err := scraper.ResolveTarget(raw)
		if !errors.Is(err, domain.ErrValidation) {
			t.Fatalf("ResolveTarget(%q) err = %v, want ErrValidation", raw, err)
		}
	}
}

func TestExtractorsValidAndMalformedFixtures(t *testing.T) {
	t.Parallel()

	// dmhy: only actual .topic-title h3 is used
	got, err := scraper.ExtractDMHYTitle(`<title>wrong</title><h3>wrong</h3><div class="box topic-title"><h3>[A &amp; B] 示例</h3></div><h3>also wrong</h3>`)
	if err != nil || got != "[A & B] 示例" {
		t.Fatalf("ExtractDMHYTitle valid = (%q, %v)", got, err)
	}
	for _, bad := range []string{
		`<title>Challenge</title><h3>wrong</h3>`,
		`<div class="topic-title"><h3></h3></div>`,
		`<div class><h3>wrong</h3></div>`,
	} {
		if _, err := scraper.ExtractDMHYTitle(bad); !errors.Is(err, domain.ErrSourceUnavailable) {
			t.Fatalf("ExtractDMHYTitle(%q) err = %v, want ErrSourceUnavailable", bad, err)
		}
	}

	// Mikan: requires p.episode-title and " - Mikan Project" document title suffix
	got, err = scraper.ExtractMikanTitle(`<title>[LoliHouse] 作品 &amp; 副标题 [1080p HEVC] - Mikan Project</title><p class="episode-title">[LoliHouse] 作品 &amp; 副标题 [1080p HEVC] [500MB]</p>`)
	if err != nil || got != "[LoliHouse] 作品 & 副标题 [1080p HEVC]" {
		t.Fatalf("ExtractMikanTitle valid = (%q, %v)", got, err)
	}
	for _, bad := range []string{
		`<title>Mikan Project</title>`,
		`<title>Please wait - Mikan Project</title>`,
		`<title>Mikan Project</title><p class="episode-title">Ignored</p>`,
		`<title> - Mikan Project</title><p class="episode-title">Ignored</p>`,
	} {
		if _, err := scraper.ExtractMikanTitle(bad); !errors.Is(err, domain.ErrSourceUnavailable) {
			t.Fatalf("ExtractMikanTitle(%q) err = %v, want ErrSourceUnavailable", bad, err)
		}
	}

	// Nyaa: requires " :: Nyaa" document title and first div.panel-heading > h3.panel-title
	nyaaHTML := `<!DOCTYPE html>
<html>
<head><title>[SubsPlease] Sousou no Frieren - 28 (1080p) [A &amp; B] :: Nyaa</title></head>
<body>
<div class="panel panel-default">
  <div class="panel-heading">
    <h3 class="panel-title">
      [SubsPlease] Sousou no Frieren - 28 (1080p) [A &amp; B]
    </h3>
  </div>
  <div class="panel-body">Info</div>
</div>
<div class="panel panel-default">
  <div class="panel-heading"><h3 class="panel-title">Comments - 5</h3></div>
</div>
</body>
</html>`
	got, err = scraper.ExtractNyaaTitle(nyaaHTML)
	if err != nil || got != "[SubsPlease] Sousou no Frieren - 28 (1080p) [A & B]" {
		t.Fatalf("ExtractNyaaTitle valid = (%q, %v)", got, err)
	}
	for _, bad := range []string{
		`<title>Just a moment...</title>`,
		`<title>404 Not Found :: Nyaa</title><h1>404 Not Found</h1>`,
		`<title>Nyaa</title><div class="panel-heading"><h3 class="panel-title">Something</h3></div>`,
		`<title> :: Nyaa</title><div class="panel-heading"><h3 class="panel-title">Something</h3></div>`,
		`<title>Something :: Nyaa</title><div class="panel-heading"><h3 class="panel-title">   </h3></div>`,
	} {
		if _, err := scraper.ExtractNyaaTitle(bad); !errors.Is(err, domain.ErrSourceUnavailable) {
			t.Fatalf("ExtractNyaaTitle(%q) err = %v, want ErrSourceUnavailable", bad, err)
		}
	}
}

func TestFetchTitleFixedOriginAndCredentialIsolation(t *testing.T) {
	t.Parallel()
	const mikanID = "0123456789abcdef0123456789abcdef01234567"

	cases := []struct {
		name         string
		inputURL     string
		wantHost     string
		wantPath     string
		responseHTML string
		wantTitle    string
	}{
		{
			name:         "dmhy canonicalizes share.dmhy.org http to https://dmhy.org",
			inputURL:     "http://share.dmhy.org/topics/view/727597_LoliHouse_Test.html",
			wantHost:     "dmhy.org",
			wantPath:     "/topics/view/727597_LoliHouse_Test.html",
			responseHTML: `<div class="topic-title"><h3>[LoliHouse] Grand Blue S3 - 12 [WebRip 1080p HEVC-10bit AAC]</h3></div>`,
			wantTitle:    "[LoliHouse] Grand Blue S3 - 12 [WebRip 1080p HEVC-10bit AAC]",
		},
		{
			name:         "mikan canonicalizes mikanime.tv uppercase hex to https://mikanani.me lowercase",
			inputURL:     "http://mikanime.tv/home/episode/" + strings.ToUpper(mikanID),
			wantHost:     "mikanani.me",
			wantPath:     "/Home/Episode/" + mikanID,
			responseHTML: `<title>[LoliHouse] 作品 [1080p HEVC] - Mikan Project</title><p class="episode-title">[LoliHouse] 作品 [500MB]</p>`,
			wantTitle:    "[LoliHouse] 作品 [1080p HEVC]",
		},
		{
			name:         "nyaa canonicalizes www.nyaa.si http to https://nyaa.si",
			inputURL:     "http://www.nyaa.si/view/1842319",
			wantHost:     "nyaa.si",
			wantPath:     "/view/1842319",
			responseHTML: `<title>[SubsPlease] Frieren - 01 (1080p) :: Nyaa</title><div class="panel-heading"><h3 class="panel-title">[SubsPlease] Frieren - 01 (1080p)</h3></div>`,
			wantTitle:    "[SubsPlease] Frieren - 01 (1080p)",
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			requests := 0
			client := newMockClient(t, func(r *http.Request) (*http.Response, error) {
				requests++
				if r.Method != http.MethodGet {
					t.Errorf("method = %s, want GET", r.Method)
				}
				if r.URL.Scheme != "https" || r.URL.Host != tc.wantHost || r.URL.Path != tc.wantPath {
					t.Errorf("request URL = %s, want https://%s%s", r.URL.String(), tc.wantHost, tc.wantPath)
				}
				if r.Header.Get("Authorization") != "" || r.Header.Get("Cookie") != "" {
					t.Errorf("unexpected credentials in headers: %v", r.Header)
				}
				if r.Header.Get("Accept-Encoding") != "identity" {
					t.Errorf("Accept-Encoding = %q, want identity", r.Header.Get("Accept-Encoding"))
				}
				return &http.Response{
					StatusCode: http.StatusOK,
					Header:     http.Header{"Content-Type": []string{"text/html; charset=utf-8"}},
					Body:       io.NopCloser(strings.NewReader(tc.responseHTML)),
					Request:    r,
				}, nil
			})

			title, err := client.FetchTitle(context.Background(), tc.inputURL)
			if err != nil {
				t.Fatalf("FetchTitle() error = %v", err)
			}
			if title != tc.wantTitle {
				t.Fatalf("FetchTitle() = %q, want %q", title, tc.wantTitle)
			}
			if requests != 1 {
				t.Fatalf("requests = %d, want 1", requests)
			}
		})
	}
}

func TestFetchFailureModesAreBoundedAndNeverFollowRedirects(t *testing.T) {
	t.Parallel()

	const targetURL = "https://nyaa.si/view/1842319"

	var gzipBuf bytes.Buffer
	gz := gzip.NewWriter(&gzipBuf)
	_, _ = gz.Write([]byte(`<title>Test :: Nyaa</title><div class="panel-heading"><h3 class="panel-title">Test</h3></div>`))
	_ = gz.Close()

	modes := []string{"redirect", "not_found", "wrong_type", "oversize", "timeout", "challenge", "compressed"}
	for _, mode := range modes {
		t.Run(mode, func(t *testing.T) {
			t.Parallel()
			requests := 0
			client := newMockClient(t, func(r *http.Request) (*http.Response, error) {
				requests++
				switch mode {
				case "timeout":
					return nil, context.DeadlineExceeded
				case "redirect":
					return &http.Response{
						StatusCode: http.StatusFound,
						Header:     http.Header{"Location": []string{"http://127.0.0.1/private"}},
						Body:       io.NopCloser(strings.NewReader("")),
						Request:    r,
					}, nil
				case "not_found":
					return &http.Response{
						StatusCode: http.StatusNotFound,
						Header:     http.Header{"Content-Type": []string{"text/html"}},
						Body:       io.NopCloser(strings.NewReader("<h1>404</h1>")),
						Request:    r,
					}, nil
				case "wrong_type":
					return &http.Response{
						StatusCode: http.StatusOK,
						Header:     http.Header{"Content-Type": []string{"application/octet-stream"}},
						Body:       io.NopCloser(strings.NewReader("binary")),
						Request:    r,
					}, nil
				case "oversize":
					return &http.Response{
						StatusCode: http.StatusOK,
						Header:     http.Header{"Content-Type": []string{"text/html"}},
						Body:       io.NopCloser(bytes.NewReader(bytes.Repeat([]byte("a"), scraper.MaxResponseBytes+1))),
						Request:    r,
					}, nil
				case "compressed":
					return &http.Response{
						StatusCode: http.StatusOK,
						Header: http.Header{
							"Content-Type":     []string{"text/html"},
							"Content-Encoding": []string{"gzip"},
						},
						Body:    io.NopCloser(bytes.NewReader(gzipBuf.Bytes())),
						Request: r,
					}, nil
				default: // challenge
					return &http.Response{
						StatusCode: http.StatusOK,
						Header:     http.Header{"Content-Type": []string{"text/html"}},
						Body:       io.NopCloser(strings.NewReader("<title>Just a moment...</title><div>secret-html-body</div>")),
						Request:    r,
					}, nil
				}
			})

			_, err := client.FetchTitle(context.Background(), targetURL)
			if !errors.Is(err, domain.ErrSourceUnavailable) {
				t.Fatalf("mode %s: err = %v, want ErrSourceUnavailable", mode, err)
			}
			if strings.Contains(err.Error(), "secret-html-body") {
				t.Fatalf("mode %s: error leaked upstream HTML: %v", mode, err)
			}
			if requests != 1 {
				t.Fatalf("mode %s: requests = %d, want 1", mode, requests)
			}
		})
	}
}

func TestScraperProxyRoutingIsolation(t *testing.T) {
	t.Parallel()

	proxyHits := 0
	proxySrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		proxyHits++
		// Verify proxy receives CONNECT or HTTP proxy request for dmhy.org.
		w.WriteHeader(http.StatusBadGateway)
	}))
	defer proxySrv.Close()

	// When UseForScraper is true, scraper routes via the configured outbound proxy.
	clientWithProxy, err := scraper.NewClient(scraper.Options{
		Proxy: domain.OutboundProxyConfig{
			URL:           proxySrv.URL,
			UseForBangumi: false,
			UseForScraper: true,
		},
		RequestTimeout:  2 * time.Second,
		TotalBudget:     3 * time.Second,
		AllowPrivateIPs: true,
	})
	if err != nil {
		t.Fatalf("NewClient() with proxy error = %v", err)
	}
	_, err = clientWithProxy.FetchTitle(context.Background(), "https://dmhy.org/topics/view/727597.html")
	if !errors.Is(err, domain.ErrSourceUnavailable) {
		t.Fatalf("FetchTitle via failing proxy err = %v, want ErrSourceUnavailable", err)
	}
	if proxyHits != 1 {
		t.Fatalf("expected scraper to hit outbound proxy once when UseForScraper=true, got %d", proxyHits)
	}

	// Unsupported host must never touch the proxy or network at all.
	_, err = clientWithProxy.FetchTitle(context.Background(), "https://unknown.example/item/1")
	if !errors.Is(err, domain.ErrSourceUnsupported) {
		t.Fatalf("FetchTitle unknown host err = %v, want ErrSourceUnsupported", err)
	}
	if proxyHits != 1 {
		t.Fatalf("unknown host should not hit proxy; hits = %d", proxyHits)
	}
}
