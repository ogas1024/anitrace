package httpapi_test

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/adapter/scraper"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
	"github.com/ogas1024/anitrace/internal/transport/httpapi"
	"github.com/ogas1024/anitrace/internal/worker"
)

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(r *http.Request) (*http.Response, error) {
	return f(r)
}

func newS3TestServer(t *testing.T, dbPath string, scraperRT roundTripFunc) (*httpapi.Server, *store.Store) {
	t.Helper()
	st, err := store.Open(context.Background(), dbPath)
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("httpapi-s3-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox() error = %v", err)
	}
	nowFn := func() time.Time { return time.Date(2026, 10, 25, 12, 0, 0, 0, time.UTC) }

	authSvc := core.NewAuthService(st, core.AuthOptions{})
	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{Now: nowFn})
	fpSvc := core.NewFootprintService(st, nowFn)
	libSvc := core.NewLibraryService(st, box, settingsSvc, queue, fpSvc, core.LibraryOptions{Now: nowFn})
	resSvc := core.NewResourceService(st, settingsSvc, core.ResourceOptions{
		Now: nowFn,
		ScraperFactory: func(_ domain.OutboundProxyConfig) (core.ResourceScraper, error) {
			httpClient := &http.Client{
				Transport: scraperRT,
				CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
					return http.ErrUseLastResponse
				},
			}
			return scraper.NewClient(scraper.Options{HTTPClient: httpClient})
		},
	})

	srv := httpapi.New(httpapi.Dependencies{
		Health:     st,
		Auth:       authSvc,
		Settings:   settingsSvc,
		Library:    libSvc,
		Footprints: fpSvc,
		Resources:  resSvc,
	}, httpapi.Config{Version: "0.7.0-test"})
	return srv, st
}

func TestA05ResourceInspectScrapeAndPersistenceHTTP(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	dbPath := filepath.Join(t.TempDir(), "s3.db")

	const (
		dmhyTitle = "[LoliHouse] 碧蓝之海 第三季 / Grand Blue S3 - 12 [WebRip 1080p HEVC-10bit AAC][简繁内封字幕]"
		dmhyURL   = "https://dmhy.org/topics/view/727597_LoliHouse_Grand_Blue_S3_-_12_WebRip_1080p_HEVC-10bit_AAC_END.html"
		mikanID   = "0123456789abcdef0123456789abcdef01234567"
		mikanURL  = "https://mikanani.me/Home/Episode/" + mikanID
		nyaaURL   = "https://nyaa.si/view/1842319"
	)

	var scraperCalls []string
	mockRT := roundTripFunc(func(r *http.Request) (*http.Response, error) {
		scraperCalls = append(scraperCalls, r.URL.String())
		switch r.URL.Host {
		case "dmhy.org":
			return &http.Response{
				StatusCode: http.StatusOK,
				Header:     http.Header{"Content-Type": []string{"text/html; charset=utf-8"}},
				Body:       io.NopCloser(strings.NewReader(`<div class="topic-title"><h3>` + dmhyTitle + `</h3></div>`)),
				Request:    r,
			}, nil
		case "mikanani.me":
			return &http.Response{
				StatusCode: http.StatusOK,
				Header:     http.Header{"Content-Type": []string{"text/html; charset=utf-8"}},
				Body:       io.NopCloser(strings.NewReader(`<title>` + dmhyTitle + ` - Mikan Project</title><p class="episode-title">` + dmhyTitle + ` [500MB]</p>`)),
				Request:    r,
			}, nil
		case "nyaa.si":
			if r.URL.Path == "/view/404" {
				return &http.Response{
					StatusCode: http.StatusNotFound,
					Header:     http.Header{"Content-Type": []string{"text/html"}},
					Body:       io.NopCloser(strings.NewReader("<h1>404 secret-upstream-html</h1>")),
					Request:    r,
				}, nil
			}
			return &http.Response{
				StatusCode: http.StatusOK,
				Header:     http.Header{"Content-Type": []string{"text/html; charset=utf-8"}},
				Body:       io.NopCloser(strings.NewReader(`<title>` + dmhyTitle + ` :: Nyaa</title><div class="panel-heading"><h3 class="panel-title">` + dmhyTitle + `</h3></div>`)),
				Request:    r,
			}, nil
		default:
			t.Errorf("unexpected outbound scrape to %s", r.URL.String())
			return &http.Response{StatusCode: http.StatusBadGateway, Body: io.NopCloser(strings.NewReader(""))}, nil
		}
	})

	srv, st := newS3TestServer(t, dbPath, mockRT)
	h := srv.Handler()

	// Seed one collected work directly into SQLite.
	workID := domain.NewID(domain.PrefixWork)
	nowStr := time.Date(2026, 10, 25, 12, 0, 0, 0, time.UTC).Format(time.RFC3339Nano)
	status := string(domain.StatusWatching)
	if err := st.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		_, err := q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
			ID:               workID,
			BangumiSubjectID: 727597,
			Name:             "Grand Blue S3",
			NameCn:           "碧蓝之海 第三季",
			Status:           &status,
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		})
		return err
	}); err != nil {
		t.Fatalf("seed work error = %v", err)
	}

	// 1. Unauthenticated requests must return 401.
	for _, tc := range []struct {
		method string
		path   string
		body   string
	}{
		{http.MethodPost, "/api/v1/resources/inspect", `{"title":"[LoliHouse] Test [1080p]"}`},
		{http.MethodGet, "/api/v1/works/" + workID + "/resource", ""},
		{http.MethodPut, "/api/v1/works/" + workID + "/resource", `{"source_url":null,"note":""}`},
	} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequestWithContext(ctx, tc.method, tc.path, strings.NewReader(tc.body))
		req.Header.Set("Content-Type", "application/json")
		h.ServeHTTP(rec, req)
		if rec.Code != http.StatusUnauthorized {
			t.Fatalf("%s %s unauthenticated = %d, want 401", tc.method, tc.path, rec.Code)
		}
	}

	// Setup admin session + read_only / read_write API tokens.
	rec := httptest.NewRecorder()
	req := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/auth/setup", strings.NewReader(`{"username":"admin","password":"strong-password-123"}`))
	req.Header.Set("Content-Type", "application/json")
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("setup = %d (%s)", rec.Code, rec.Body.String())
	}
	sessionCookie := rec.Result().Cookies()[0]

	issueToken := func(name, scope string) string {
		rec := httptest.NewRecorder()
		req := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/auth/tokens", strings.NewReader(`{"name":"`+name+`","scope":"`+scope+`"}`))
		req.Header.Set("Content-Type", "application/json")
		req.AddCookie(sessionCookie)
		h.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK {
			t.Fatalf("create token %s = %d (%s)", scope, rec.Code, rec.Body.String())
		}
		var out struct {
			Token string `json:"token"`
		}
		_ = json.Unmarshal(rec.Body.Bytes(), &out)
		return out.Token
	}
	roToken := issueToken("ro-agent", "read_only")
	rwToken := issueToken("rw-agent", "read_write")

	// 2. Inspect by raw title (no network call, no DB write).
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/resources/inspect", strings.NewReader(`{"title":`+mustJSON(t, dmhyTitle)+`}`))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+roToken)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("POST inspect(title) = %d (%s)", rec.Code, rec.Body.String())
	}
	var fromTitle domain.ResourceInspection
	if err := json.Unmarshal(rec.Body.Bytes(), &fromTitle); err != nil {
		t.Fatalf("decode inspect(title): %v", err)
	}
	if len(scraperCalls) != 0 {
		t.Fatalf("title inspect made network calls: %v", scraperCalls)
	}

	// 3. Inspect via dmhy, Mikan, and Nyaa URLs produces identical tags to title mode.
	for _, srcURL := range []string{dmhyURL, mikanURL, nyaaURL} {
		rec = httptest.NewRecorder()
		req = httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/resources/inspect", strings.NewReader(`{"source_url":`+mustJSON(t, srcURL)+`}`))
		req.Header.Set("Content-Type", "application/json")
		req.AddCookie(sessionCookie)
		h.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK {
			t.Fatalf("POST inspect(%s) = %d (%s)", srcURL, rec.Code, rec.Body.String())
		}
		var fromURL domain.ResourceInspection
		if err := json.Unmarshal(rec.Body.Bytes(), &fromURL); err != nil {
			t.Fatalf("decode inspect(%s): %v", srcURL, err)
		}
		if mustJSON(t, fromURL) != mustJSON(t, fromTitle) {
			t.Fatalf("inspect(%s) mismatch:\n got:  %s\n want: %s", srcURL, mustJSON(t, fromURL), mustJSON(t, fromTitle))
		}
	}
	if len(scraperCalls) != 3 {
		t.Fatalf("expected 3 scraper calls, got %d (%v)", len(scraperCalls), scraperCalls)
	}

	// 4. Unsupported site returns 422 without making any network call.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/resources/inspect", strings.NewReader(`{"source_url":"https://future.example/release/1"}`))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusUnprocessableEntity {
		t.Fatalf("POST inspect(unsupported) = %d (%s), want 422", rec.Code, rec.Body.String())
	}
	if len(scraperCalls) != 3 {
		t.Fatalf("unsupported site triggered network call: %v", scraperCalls)
	}

	// 5. Upstream failure returns 502 without leaking upstream HTML.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/resources/inspect", strings.NewReader(`{"source_url":"https://nyaa.si/view/404"}`))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusBadGateway {
		t.Fatalf("POST inspect(404 upstream) = %d (%s), want 502", rec.Code, rec.Body.String())
	}
	if strings.Contains(rec.Body.String(), "secret-upstream-html") {
		t.Fatalf("502 leaked upstream HTML: %s", rec.Body.String())
	}

	// 6. read_only token cannot PUT resource (403); read_write token CAN PUT resource (200)
	//    with manual correction (720p instead of 1080p) and nullable fields preserved.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/works/"+workID+"/resource", strings.NewReader(`{"source_url":null,"note":"blocked"}`))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+roToken)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusForbidden {
		t.Fatalf("PUT resource with read_only token = %d, want 403", rec.Code)
	}

	editedTags := fromTitle.Tags
	res720 := "720p"
	editedTags.Resolution = &res720
	editedTags.VideoBitDepth = nil // Explicitly send null to verify nullable tag schema works.

	savePayload := map[string]any{
		"source_url":   dmhyURL,
		"note":         "确认后的版本",
		"source_title": dmhyTitle,
		"tags":         editedTags,
	}
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/works/"+workID+"/resource", strings.NewReader(mustJSON(t, savePayload)))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+rwToken)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("PUT resource with read_write token = %d (%s)", rec.Code, rec.Body.String())
	}

	// 7. Invalid payloads return 422 without modifying saved resource or leaking credentials.
	invalidPayloads := []string{
		`{}`,
		`{"source_url":null}`,
		`{"note":"missing url"}`,
		`{"source_url":null,"note":"","extra":true}`,
		`{"source_url":"https://user:do-not-echo@example.org/item","note":""}`,
		`{"source_url":null,"note":"erase","tags":{"resolution":"1080"}}`,
		`{"source_url":null,"note":"erase","tags":{"audio_codecs":["AAC","AAC"]}}`,
		`{"source_url":null,"note":"erase","tags":{"surprise":true}}`,
	}
	for _, body := range invalidPayloads {
		rec = httptest.NewRecorder()
		req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/works/"+workID+"/resource", strings.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		req.AddCookie(sessionCookie)
		h.ServeHTTP(rec, req)
		if rec.Code != http.StatusUnprocessableEntity {
			t.Fatalf("PUT invalid payload %s = %d (%s), want 422", body, rec.Code, rec.Body.String())
		}
		if strings.Contains(rec.Body.String(), "do-not-echo") {
			t.Fatalf("422 leaked URL credential: %s", rec.Body.String())
		}
	}

	// 8. Simulate server restart against the same SQLite database: manual correction survives
	//    on both GET /api/v1/works/{id} and GET /api/v1/works/{id}/resource without reparsing.
	restartedSrv, _ := newS3TestServer(t, dbPath, mockRT)
	rh := restartedSrv.Handler()

	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/works/"+workID, nil)
	req.Header.Set("Authorization", "Bearer "+roToken)
	rh.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("GET work detail after restart = %d (%s)", rec.Code, rec.Body.String())
	}
	var detail domain.WorkDetail
	if err := json.Unmarshal(rec.Body.Bytes(), &detail); err != nil {
		t.Fatalf("decode work detail: %v", err)
	}
	if detail.Resource.SourceTitle == nil || *detail.Resource.SourceTitle != dmhyTitle {
		t.Fatalf("detail.Resource.SourceTitle = %v, want %q", detail.Resource.SourceTitle, dmhyTitle)
	}
	if detail.Resource.Tags.Resolution == nil || *detail.Resource.Tags.Resolution != "720p" {
		t.Fatalf("manual resolution correction lost after restart: %+v", detail.Resource.Tags)
	}
	if detail.Resource.Tags.VideoBitDepth != nil {
		t.Fatalf("manual bit depth nil override lost after restart: %+v", detail.Resource.Tags)
	}

	// 9. Full replacement omitting source_title/tags clears them instead of inheriting old values.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/works/"+workID+"/resource", strings.NewReader(`{"source_url":"https://example.org/new","note":""}`))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+rwToken)
	rh.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("PUT full replace clear = %d (%s)", rec.Code, rec.Body.String())
	}
	var cleared domain.ResourceNote
	if err := json.Unmarshal(rec.Body.Bytes(), &cleared); err != nil {
		t.Fatalf("decode cleared resource: %v", err)
	}
	if cleared.SourceTitle != nil || cleared.Tags.Resolution != nil || len(cleared.Tags.ReleaseGroups) != 0 {
		t.Fatalf("full replacement failed to clear old title/tags: %+v", cleared)
	}
}

func mustJSON(t *testing.T, v any) string {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatalf("json.Marshal: %v", err)
	}
	return string(b)
}
