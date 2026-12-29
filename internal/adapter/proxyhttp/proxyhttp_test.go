package proxyhttp_test

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"

	"github.com/ogas1024/anitrace/internal/adapter/proxyhttp"
	"github.com/ogas1024/anitrace/internal/domain"
)

func TestValidateProxyURL(t *testing.T) {
	t.Parallel()

	valid := []string{
		"",
		"http://127.0.0.1:7890",
		"https://proxy.example.com:8443",
		"socks5://127.0.0.1:1080",
		"socks5h://user:pass@proxy.example.com:1080",
	}
	for _, u := range valid {
		if err := proxyhttp.ValidateProxyURL(u); err != nil {
			t.Fatalf("ValidateProxyURL(%q) unexpected error: %v", u, err)
		}
	}

	invalid := []string{
		"ftp://proxy.example.com:21",
		"http://",
		"://bad-url",
	}
	for _, u := range invalid {
		if err := proxyhttp.ValidateProxyURL(u); err == nil {
			t.Fatalf("ValidateProxyURL(%q) expected error, got nil", u)
		}
	}
}

func TestSSRFBlocksLoopbackAndPrivateIPs(t *testing.T) {
	t.Parallel()

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))
	defer srv.Close()

	client, err := proxyhttp.BuildClient(domain.OutboundProxyConfig{}, proxyhttp.ServiceScraper, proxyhttp.Options{})
	if err != nil {
		t.Fatalf("BuildClient() error = %v", err)
	}

	req, err := http.NewRequestWithContext(context.Background(), http.MethodGet, srv.URL, nil)
	if err != nil {
		t.Fatalf("NewRequestWithContext() error = %v", err)
	}
	resp, err := client.Do(req)
	if err == nil {
		_ = resp.Body.Close()
		t.Fatal("expected SSRF guard to block loopback httptest server")
	}
	if !errors.Is(err, domain.ErrUnsafeURL) {
		t.Fatalf("expected ErrUnsafeURL, got %v", err)
	}
}

func TestPerServiceHTTPProxyRouting(t *testing.T) {
	t.Parallel()

	var proxyHits atomic.Int32
	proxySrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		proxyHits.Add(1)
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("via-proxy"))
	}))
	defer proxySrv.Close()

	cfg := domain.OutboundProxyConfig{
		URL:           proxySrv.URL,
		UseForBangumi: true,
		UseForScraper: false,
	}

	if !proxyhttp.ShouldUseProxy(cfg, proxyhttp.ServiceBangumi) {
		t.Fatal("expected Bangumi to use proxy")
	}
	if proxyhttp.ShouldUseProxy(cfg, proxyhttp.ServiceScraper) {
		t.Fatal("expected Scraper not to use proxy")
	}
	if proxyhttp.ShouldUseProxy(cfg, proxyhttp.ServiceDirect) {
		t.Fatal("expected Direct service never to use proxy")
	}

	// Build a client for Bangumi (uses proxySrv) targeting a public-looking URL.
	client, err := proxyhttp.BuildClient(cfg, proxyhttp.ServiceBangumi, proxyhttp.Options{})
	if err != nil {
		t.Fatalf("BuildClient() error = %v", err)
	}
	req, err := http.NewRequestWithContext(context.Background(), http.MethodGet, "http://api.bgm.tv/v0/me", nil)
	if err != nil {
		t.Fatalf("NewRequestWithContext() error = %v", err)
	}
	resp, err := client.Do(req)
	if err != nil {
		t.Fatalf("client.Do() via proxy error = %v", err)
	}
	_ = resp.Body.Close()
	if proxyHits.Load() != 1 {
		t.Fatalf("proxyHits = %d, want 1", proxyHits.Load())
	}
}
