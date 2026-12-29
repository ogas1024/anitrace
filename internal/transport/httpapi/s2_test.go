package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/bangumi"
	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/transport/httpapi"
	"github.com/ogas1024/anitrace/internal/worker"
)

func newFullTestServer(t *testing.T, bgmBaseURL string, bgmHTTP *http.Client) (*httpapi.Server, *worker.Queue) {
	t.Helper()
	st, err := store.Open(context.Background(), filepath.Join(t.TempDir(), "s2.db"))
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("httpapi-s2-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox() error = %v", err)
	}
	nowFn := func() time.Time { return time.Date(2026, 9, 1, 12, 0, 0, 0, time.UTC) }

	authSvc := core.NewAuthService(st, core.AuthOptions{})
	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{Now: nowFn})
	fpSvc := core.NewFootprintService(st, nowFn)
	libSvc := core.NewLibraryService(st, box, settingsSvc, queue, fpSvc, core.LibraryOptions{
		ClientFactory: func(token string, _ domain.OutboundProxyConfig) (core.BangumiClient, error) {
			return bangumi.NewClient(bangumi.Options{
				BaseURL:    bgmBaseURL,
				Token:      token,
				HTTPClient: bgmHTTP,
			})
		},
		Now: nowFn,
	})

	srv := httpapi.New(httpapi.Dependencies{
		Health:     st,
		Auth:       authSvc,
		Settings:   settingsSvc,
		Library:    libSvc,
		Footprints: fpSvc,
	}, httpapi.Config{Version: "0.7.0-test"})
	return srv, queue
}

func TestS2EndToEndBangumiAndFootprintsHTTP(t *testing.T) {
	t.Parallel()
	ctx := context.Background()

	mockBGM := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/v0/me":
			_, _ = w.Write([]byte(`{"id":77,"username":"ogas","nickname":"Ogas"}`))
		case r.Method == http.MethodGet && r.URL.Path == "/v0/users/ogas/collections":
			_, _ = w.Write([]byte(`{"total":1,"limit":50,"offset":0,"data":[{"subject_id":400602,"type":3,"updated_at":"2026-08-01T00:00:00Z","subject":{"id":400602,"type":2,"name":"Sousou no Frieren","name_cn":"葬送的芙莉莲","eps":2}}]}`))
		case r.Method == http.MethodGet && r.URL.Path == "/v0/users/-/collections/400602/episodes":
			_, _ = w.Write([]byte(`{"total":2,"limit":100,"offset":0,"data":[{"type":0,"episode":{"id":501,"subject_id":400602,"type":0,"sort":1,"name":"EP 1"}},{"type":0,"episode":{"id":502,"subject_id":400602,"type":0,"sort":2,"name":"EP 2"}}]}`))
		case r.Method == http.MethodPost && r.URL.Path == "/v0/search/subjects":
			_, _ = w.Write([]byte(`{"total":1,"limit":20,"offset":0,"data":[{"id":400602,"type":2,"name":"Sousou no Frieren","name_cn":"葬送的芙莉莲","eps":2}]}`))
		case r.Method == http.MethodPost && r.URL.Path == "/v0/users/-/collections/400602":
			w.WriteHeader(http.StatusAccepted)
		case r.Method == http.MethodPatch && r.URL.Path == "/v0/users/-/collections/400602/episodes":
			w.WriteHeader(http.StatusNoContent)
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer mockBGM.Close()

	srv, queue := newFullTestServer(t, mockBGM.URL, mockBGM.Client())
	h := srv.Handler()

	// Setup admin session.
	rec := httptest.NewRecorder()
	req := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/auth/setup", strings.NewReader(`{"username":"admin","password":"strong-password-123"}`))
	req.Header.Set("Content-Type", "application/json")
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("setup = %d (%s)", rec.Code, rec.Body.String())
	}
	sessionCookie := rec.Result().Cookies()[0]

	// Issue a read_only Bearer token to test scope enforcement.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/auth/tokens", strings.NewReader(`{"name":"ro","scope":"read_only"}`))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	var roIssued struct {
		Token string `json:"token"`
	}
	_ = json.Unmarshal(rec.Body.Bytes(), &roIssued)

	// 1. Configure Bangumi via admin session.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/integrations/bangumi", strings.NewReader(`{"token":"my-bgm-token"}`))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("PUT /api/v1/integrations/bangumi = %d (%s)", rec.Code, rec.Body.String())
	}

	// Process initial sync job.
	if processed, err := queue.ProcessOne(ctx); err != nil || !processed {
		t.Fatalf("sync ProcessOne = (%v, %v)", processed, err)
	}

	// 2. List works with FTS5 search.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/works?status=watching&q=%E8%8A%99%E8%8E%89%E8%8E%B2", nil)
	req.Header.Set("Authorization", "Bearer "+roIssued.Token)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /api/v1/works = %d (%s)", rec.Code, rec.Body.String())
	}
	var worksPage domain.WorkListPage
	if err := json.Unmarshal(rec.Body.Bytes(), &worksPage); err != nil {
		t.Fatalf("unmarshal works: %v", err)
	}
	if worksPage.Total != 1 || len(worksPage.Items) != 1 {
		t.Fatalf("expected 1 work, got %+v", worksPage)
	}
	workID := worksPage.Items[0].ID

	// 3. Get work detail (lazily caches 2 episodes).
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/works/"+workID, nil)
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /api/v1/works/{id} = %d (%s)", rec.Code, rec.Body.String())
	}
	var detail domain.WorkDetail
	_ = json.Unmarshal(rec.Body.Bytes(), &detail)
	if len(detail.Episodes) != 2 {
		t.Fatalf("expected 2 episodes, got %d", len(detail.Episodes))
	}

	// 4. read_only token cannot mutate work status (403).
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/works/"+workID+"/status", strings.NewReader(`{"status":"completed"}`))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+roIssued.Token)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusForbidden {
		t.Fatalf("read_only PUT status = %d, want 403", rec.Code)
	}

	// 5. Mark episodes up to 2 + mark work completed via session.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/works/"+workID+"/episodes/mark-up-to", strings.NewReader(`{"up_to_sort":2}`))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("POST mark-up-to = %d (%s)", rec.Code, rec.Body.String())
	}

	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/works/"+workID+"/status", strings.NewReader(`{"status":"completed"}`))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("PUT status = %d (%s)", rec.Code, rec.Body.String())
	}

	// 6. Verify /api/v1/footprints returns folded "EP 1–2 · 已看完".
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/footprints?year=2026", nil)
	req.Header.Set("Authorization", "Bearer "+roIssued.Token)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /api/v1/footprints = %d (%s)", rec.Code, rec.Body.String())
	}
	var timeline domain.FootprintTimeline
	_ = json.Unmarshal(rec.Body.Bytes(), &timeline)
	if len(timeline.Groups) != 1 || timeline.Groups[0].Summary != "EP 1–2 · 已看完" {
		t.Fatalf("unexpected timeline: %+v", timeline)
	}

	// 7. Read-only Bangumi search annotates local_status=completed.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/search/bangumi?q=Frieren", nil)
	req.Header.Set("Authorization", "Bearer "+roIssued.Token)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /api/v1/search/bangumi = %d (%s)", rec.Code, rec.Body.String())
	}
	var searchRes domain.BangumiSearchResult
	_ = json.Unmarshal(rec.Body.Bytes(), &searchRes)
	if len(searchRes.Items) != 1 || searchRes.Items[0].LocalStatus == nil || *searchRes.Items[0].LocalStatus != domain.StatusCompleted {
		t.Fatalf("unexpected search result: %+v", searchRes)
	}
}
