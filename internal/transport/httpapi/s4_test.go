package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/bangumi"
	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/adapter/emby"
	"github.com/ogas1024/anitrace/internal/adapter/tmdb"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/mapping"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
	"github.com/ogas1024/anitrace/internal/transport/httpapi"
	"github.com/ogas1024/anitrace/internal/worker"
)

type httpMockEmbyClient struct {
	mu          sync.Mutex
	snapshot    []emby.Item
	playedItems []emby.Item
}

func (m *httpMockEmbyClient) GetServerInfo(_ context.Context) (emby.ServerInfo, error) {
	return emby.ServerInfo{ID: "srv-http", ServerName: "HTTP Emby"}, nil
}
func (m *httpMockEmbyClient) ListLibraries(_ context.Context) ([]emby.LibraryFolder, error) {
	return []emby.LibraryFolder{{ID: "lib-anime", Name: "Anime", CollectionType: "tvshows"}}, nil
}
func (m *httpMockEmbyClient) ListUsers(_ context.Context) ([]emby.User, error) {
	return []emby.User{{ID: "u-1", Name: "Ogas"}}, nil
}
func (m *httpMockEmbyClient) ListLibrarySnapshot(_ context.Context, _ string, _ []string) ([]emby.Item, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	return append([]emby.Item(nil), m.snapshot...), nil
}
func (m *httpMockEmbyClient) ListUserPlayedItems(_ context.Context, _, _ string, _ []string) ([]emby.Item, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	return append([]emby.Item(nil), m.playedItems...), nil
}

type httpMockTMDBClient struct{}

func (httpMockTMDBClient) Validate(_ context.Context) error { return nil }
func (httpMockTMDBClient) SearchMulti(_ context.Context, _ string) (tmdb.SearchPage, error) {
	return tmdb.SearchPage{Page: 1, TotalPages: 1}, nil
}

type httpNoopBangumiClient struct{}

func (httpNoopBangumiClient) GetMe(_ context.Context) (bangumi.User, error) {
	return bangumi.User{ID: 1, Username: "ogas"}, nil
}
func (httpNoopBangumiClient) ListAllAnimeCollections(_ context.Context, _ string) ([]bangumi.CollectionEntry, error) {
	return nil, nil
}
func (httpNoopBangumiClient) GetSubject(_ context.Context, _ int64) (bangumi.Subject, error) {
	return bangumi.Subject{}, nil
}
func (httpNoopBangumiClient) ListUserSubjectEpisodes(_ context.Context, _ int64) ([]bangumi.EpisodeEntry, error) {
	return nil, nil
}
func (httpNoopBangumiClient) ListSubjectEpisodes(_ context.Context, _ int64) ([]bangumi.EpisodeEntry, error) {
	return nil, nil
}
func (httpNoopBangumiClient) SearchAnime(_ context.Context, _ string, _, _ int) (bangumi.SearchPage, error) {
	return bangumi.SearchPage{}, nil
}
func (httpNoopBangumiClient) UpsertCollection(_ context.Context, _ int64, _ domain.CollectionStatus) error {
	return nil
}
func (httpNoopBangumiClient) UpdateEpisode(_ context.Context, _ int64, _ domain.EpisodeStatus) error {
	return nil
}
func (httpNoopBangumiClient) BatchUpdateEpisodes(_ context.Context, _ int64, _ []int64, _ domain.EpisodeStatus) error {
	return nil
}

func TestS4EmbyEndToEndHTTP_A06_A07_A08(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	dbPath := filepath.Join(t.TempDir(), "s4_http.db")
	st, err := store.Open(ctx, dbPath)
	if err != nil {
		t.Fatalf("store.Open: %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("httpapi-s4-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox: %v", err)
	}
	nowFn := func() time.Time { return time.Date(2026, 7, 1, 12, 0, 0, 0, time.UTC) }

	s0, s1, e1, e2 := 0, 1, 1, 2
	mockEmby := &httpMockEmbyClient{
		snapshot: []emby.Item{
			{ID: "ser-1", Name: "Frieren", Type: "Series", ServerID: "srv-http", ProviderIDs: map[string]string{"tmdb": "209867"}},
			{ID: "sea-0", Name: "Specials", Type: "Season", ServerID: "srv-http", SeriesID: "ser-1", IndexNumber: &s0},
			{ID: "ep-s0-1", Name: "Special 1", Type: "Episode", ServerID: "srv-http", SeriesID: "ser-1", SeasonID: "sea-0", ParentIndexNumber: &s0, IndexNumber: &e1, PremiereDate: "2024-03-22", LocationType: "Remote"},
			{ID: "sea-1", Name: "Season 1", Type: "Season", ServerID: "srv-http", SeriesID: "ser-1", IndexNumber: &s1},
			{ID: "ep-1", Name: "Ep 1", Type: "Episode", ServerID: "srv-http", SeriesID: "ser-1", SeasonID: "sea-1", ParentIndexNumber: &s1, IndexNumber: &e1, PremiereDate: "2023-09-29", LocationType: "Remote"},
			{ID: "ep-2", Name: "Ep 2", Type: "Episode", ServerID: "srv-http", SeriesID: "ser-1", SeasonID: "sea-1", ParentIndexNumber: &s1, IndexNumber: &e2, PremiereDate: "2023-10-06", LocationType: "Remote"},
		},
	}

	authSvc := core.NewAuthService(st, core.AuthOptions{})
	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{Now: nowFn})
	fpSvc := core.NewFootprintService(st, nowFn)
	libSvc := core.NewLibraryService(st, box, settingsSvc, queue, fpSvc, core.LibraryOptions{
		Now: nowFn,
		ClientFactory: func(_ string, _ domain.OutboundProxyConfig) (core.BangumiClient, error) {
			return httpNoopBangumiClient{}, nil
		},
	})
	resSvc := core.NewResourceService(st, settingsSvc, core.ResourceOptions{Now: nowFn})
	embySvc := core.NewEmbyService(st, box, settingsSvc, queue, fpSvc, core.EmbyOptions{
		Now: nowFn,
		MappingTable: mapping.NewTable(map[int64]mapping.Target{
			400602: {Kind: "tv", ID: "209867"},
		}),
		EmbyClientFactory: func(_, _ string) (core.EmbyClient, error) { return mockEmby, nil },
		TMDBClientFactory: func(_ string, _ domain.OutboundProxyConfig) (core.TMDBClient, error) {
			return httpMockTMDBClient{}, nil
		},
	})

	srv := httpapi.New(httpapi.Dependencies{
		Health:     st,
		Auth:       authSvc,
		Settings:   settingsSvc,
		Library:    libSvc,
		Footprints: fpSvc,
		Resources:  resSvc,
		Emby:       embySvc,
	}, httpapi.Config{Version: "0.7.0-test"})
	h := srv.Handler()

	// 1. Setup admin session + read_only token + read_write token.
	setupReq := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/auth/setup", strings.NewReader(`{"username":"admin","password":"strongpassword123"}`))
	setupReq.Header.Set("Content-Type", "application/json")
	setupRec := httptest.NewRecorder()
	h.ServeHTTP(setupRec, setupReq)
	if setupRec.Code != http.StatusOK {
		t.Fatalf("setup admin status = %d body=%s", setupRec.Code, setupRec.Body.String())
	}
	sessionCookie := setupRec.Result().Cookies()[0]

	doSession := func(method, path, body string) *httptest.ResponseRecorder {
		req := httptest.NewRequestWithContext(ctx, method, path, strings.NewReader(body))
		if body != "" {
			req.Header.Set("Content-Type", "application/json")
		}
		req.AddCookie(sessionCookie)
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, req)
		return rec
	}

	// Create read_only token to verify permission enforcement.
	tokRec := doSession(http.MethodPost, "/api/v1/auth/tokens", `{"name":"ro-cli","scope":"read_only"}`)
	if tokRec.Code != http.StatusOK {
		t.Fatalf("create token status=%d", tokRec.Code)
	}
	var issuedTok struct {
		Token string `json:"token"`
	}
	_ = json.Unmarshal(tokRec.Body.Bytes(), &issuedTok)

	// Verify API token cannot modify Emby credentials (403).
	forbidReq := httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/integrations/emby", strings.NewReader(`{"base_url":"http://emby:8096","api_key":"k"}`))
	forbidReq.Header.Set("Content-Type", "application/json")
	forbidReq.Header.Set("Authorization", "Bearer "+issuedTok.Token)
	forbidRec := httptest.NewRecorder()
	h.ServeHTTP(forbidRec, forbidReq)
	if forbidRec.Code != http.StatusForbidden {
		t.Fatalf("expected 403 when API token tries to configure Emby, got %d", forbidRec.Code)
	}

	// Seed 3 works: 1 matched TV (wish), 1 unmatched wish (missing), 1 OVA (for manual Season 00 bind).
	nowStr := nowFn().Format(time.RFC3339Nano)
	wish := "wish"
	var wFrieren, wMissing, wOVA sqlcgen.Work
	err = st.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		var e error
		wFrieren, e = q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
			ID: domain.NewID(domain.PrefixWork), BangumiSubjectID: 400602, Name: "Sousou no Frieren", NameCn: "葬送的芙莉莲",
			AirDate: "2023-09-29", TotalEpisodes: 2, Status: &wish, CreatedAt: nowStr, UpdatedAt: nowStr,
		})
		if e != nil {
			return e
		}
		_, _ = q.UpsertEpisode(ctx, sqlcgen.UpsertEpisodeParams{
			ID: domain.NewID(domain.PrefixEpisode), WorkID: wFrieren.ID, BangumiEpisodeID: 9001,
			EpType: 0, Sort: 1, Name: "Ep 1", AirDate: "2023-09-29", Status: "uncollected", UpdatedAt: nowStr,
		})
		_, _ = q.UpsertEpisode(ctx, sqlcgen.UpsertEpisodeParams{
			ID: domain.NewID(domain.PrefixEpisode), WorkID: wFrieren.ID, BangumiEpisodeID: 9002,
			EpType: 0, Sort: 2, Name: "Ep 2", AirDate: "2023-10-06", Status: "uncollected", UpdatedAt: nowStr,
		})
		wMissing, e = q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
			ID: domain.NewID(domain.PrefixWork), BangumiSubjectID: 999999, Name: "Not In Emby", NameCn: "未入库番剧",
			AirDate: "2026-04-01", TotalEpisodes: 12, Status: &wish, CreatedAt: nowStr, UpdatedAt: nowStr,
		})
		if e != nil {
			return e
		}
		wOVA, e = q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
			ID: domain.NewID(domain.PrefixWork), BangumiSubjectID: 400699, Name: "Frieren Mini", NameCn: "芙莉莲特别篇",
			AirDate: "2024-03-22", TotalEpisodes: 1, Status: &wish, CreatedAt: nowStr, UpdatedAt: nowStr,
		})
		return e
	})
	if err != nil {
		t.Fatalf("seed works: %v", err)
	}

	// 2. Configure Emby via HTTP with watch sync enabled.
	cfgRec := doSession(http.MethodPut, "/api/v1/integrations/emby", `{
		"base_url": "http://emby:8096",
		"api_key": "emby-secret",
		"library_ids": ["lib-anime"],
		"watch_sync_enabled": true,
		"watch_user_id": "u-1"
	}`)
	if cfgRec.Code != http.StatusOK {
		t.Fatalf("configure emby status=%d body=%s", cfgRec.Code, cfgRec.Body.String())
	}
	var cfgResp domain.EmbyConfigStatus
	if err := json.Unmarshal(cfgRec.Body.Bytes(), &cfgResp); err != nil {
		t.Fatalf("decode emby config response: %v", err)
	}
	if cfgResp.WebhookSecret == "" {
		t.Fatalf("expected one-time webhook_secret on initial configure")
	}

	// Subsequent GET must NOT expose webhook_secret.
	getCfgRec := doSession(http.MethodGet, "/api/v1/integrations/emby", "")
	if getCfgRec.Code != http.StatusOK || strings.Contains(getCfgRec.Body.String(), cfgResp.WebhookSecret) {
		t.Fatalf("GET /integrations/emby leaked secret or failed: code=%d body=%s", getCfgRec.Code, getCfgRec.Body.String())
	}

	// Drain initial emby_sync & emby_watch_poll (baseline) jobs.
	for {
		ok, err := queue.ProcessOne(ctx)
		if err != nil {
			t.Fatalf("queue.ProcessOne: %v", err)
		}
		if !ok {
			break
		}
	}

	// A06: Verify GET /api/v1/works?status=wish&media_status=missing finds wMissing (and wOVA before manual bind).
	missingRec := doSession(http.MethodGet, "/api/v1/works?status=wish&media_status=missing", "")
	if missingRec.Code != http.StatusOK {
		t.Fatalf("list missing works status=%d", missingRec.Code)
	}
	var missingPage domain.WorkListPage
	_ = json.Unmarshal(missingRec.Body.Bytes(), &missingPage)
	if missingPage.Total != 2 {
		t.Fatalf("expected 2 missing wish works, got %d (%+v)", missingPage.Total, missingPage.Items)
	}
	foundMissing := false
	for _, item := range missingPage.Items {
		if item.ID == wMissing.ID {
			foundMissing = true
		}
	}
	if !foundMissing {
		t.Fatalf("expected %s in missing works", wMissing.ID)
	}

	// A07: Visual manual picker HTTP flow -> Season 00 -> manual bind.
	seasonsRec := doSession(http.MethodGet, "/api/v1/emby/series/ser-1/seasons", "")
	if seasonsRec.Code != http.StatusOK || !strings.Contains(seasonsRec.Body.String(), `"sea-0"`) {
		t.Fatalf("list seasons missing Season 00: code=%d body=%s", seasonsRec.Code, seasonsRec.Body.String())
	}
	bindRec := doSession(http.MethodPut, "/api/v1/works/"+wOVA.ID+"/media-bindings", `{
		"bindings": [{"emby_item_id": "sea-0", "kind": "season", "episode_start": 1, "episode_end": 1}]
	}`)
	if bindRec.Code != http.StatusOK || !strings.Contains(bindRec.Body.String(), `"in_library"`) {
		t.Fatalf("manual bind failed: code=%d body=%s", bindRec.Code, bindRec.Body.String())
	}
	detailRec := doSession(http.MethodGet, "/api/v1/works/"+wOVA.ID, "")
	if detailRec.Code != http.StatusOK || !strings.Contains(detailRec.Body.String(), `"sea-0"`) {
		t.Fatalf("work detail missing media_bindings: code=%d body=%s", detailRec.Code, detailRec.Body.String())
	}

	// A08: Webhook wakeup over HTTP (both URL token and Header secret) triggers immediate watch poll.
	badWH := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/integrations/emby/webhook?token=bad", strings.NewReader(`{}`))
	badWH.Header.Set("Content-Type", "application/json")
	badWHRec := httptest.NewRecorder()
	h.ServeHTTP(badWHRec, badWH)
	if badWHRec.Code != http.StatusUnauthorized {
		t.Fatalf("expected 401 for invalid webhook token, got %d", badWHRec.Code)
	}

	// User watches ep-1 on Emby (Played=true).
	mockEmby.mu.Lock()
	mockEmby.playedItems = []emby.Item{
		{
			ID: "ep-1", Type: "Episode", ServerID: "srv-http", SeriesID: "ser-1", SeasonID: "sea-1",
			ParentIndexNumber: &s1, IndexNumber: &e1, LocationType: "Remote",
			UserData: &emby.UserData{Played: true, LastPlayedDate: "2026-07-01T15:00:00Z"},
		},
	}
	mockEmby.mu.Unlock()

	// Trigger webhook via Header Secret.
	whReq := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/integrations/emby/webhook", strings.NewReader(`{
		"Event": "playback.stop",
		"Server": {"Id": "srv-http"},
		"User": {"Id": "u-1"},
		"PlaybackInfo": {"PlayedToCompletion": true}
	}`))
	whReq.Header.Set("Content-Type", "application/json")
	whReq.Header.Set("X-Emby-Webhook-Secret", cfgResp.WebhookSecret)
	whRec := httptest.NewRecorder()
	h.ServeHTTP(whRec, whReq)
	if whRec.Code != http.StatusAccepted {
		t.Fatalf("expected 202 from header webhook, got %d body=%s", whRec.Code, whRec.Body.String())
	}

	// Also verify URL ?token= works.
	whURLReq := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/integrations/emby/webhook?token="+cfgResp.WebhookSecret, strings.NewReader(`{"Event":"item.markplayed"}`))
	whURLReq.Header.Set("Content-Type", "application/json")
	whURLRec := httptest.NewRecorder()
	h.ServeHTTP(whURLRec, whURLReq)
	if whURLRec.Code != http.StatusAccepted {
		t.Fatalf("expected 202 from query-token webhook, got %d body=%s", whURLRec.Code, whURLRec.Body.String())
	}

	// Drain worker queue.
	for {
		ok, err := queue.ProcessOne(ctx)
		if err != nil {
			t.Fatalf("queue.ProcessOne after webhook: %v", err)
		}
		if !ok {
			break
		}
	}

	// Verify Frieren was promoted wish -> watching and EP 1 is completed.
	frierenRec := doSession(http.MethodGet, "/api/v1/works/"+wFrieren.ID, "")
	if frierenRec.Code != http.StatusOK {
		t.Fatalf("get frieren detail status=%d", frierenRec.Code)
	}
	var frierenDetail domain.WorkDetail
	_ = json.Unmarshal(frierenRec.Body.Bytes(), &frierenDetail)
	if frierenDetail.Work.Status == nil || *frierenDetail.Work.Status != domain.StatusWatching {
		t.Fatalf("expected Frieren promoted to watching, got %v", frierenDetail.Work.Status)
	}
	if frierenDetail.MainEpisodesWatched != 1 || frierenDetail.AllMainEpisodesWatched {
		t.Fatalf("expected 1/2 episodes watched, got %+v", frierenDetail)
	}
}
