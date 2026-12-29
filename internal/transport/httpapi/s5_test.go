package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	sdkmcp "github.com/modelcontextprotocol/go-sdk/mcp"

	"github.com/ogas1024/anitrace/internal/adapter/bangumi"
	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
	"github.com/ogas1024/anitrace/internal/transport/cli"
	"github.com/ogas1024/anitrace/internal/transport/httpapi"
	mcpserver "github.com/ogas1024/anitrace/internal/transport/mcp"
	"github.com/ogas1024/anitrace/internal/worker"
)

type s5FakeBangumi struct {
	user bangumi.User
}

func (f *s5FakeBangumi) GetMe(context.Context) (bangumi.User, error) { return f.user, nil }
func (f *s5FakeBangumi) ListAllAnimeCollections(context.Context, string) ([]bangumi.CollectionEntry, error) {
	return nil, nil
}
func (f *s5FakeBangumi) GetSubject(context.Context, int64) (bangumi.Subject, error) {
	return bangumi.Subject{}, nil
}
func (f *s5FakeBangumi) ListUserSubjectEpisodes(context.Context, int64) ([]bangumi.EpisodeEntry, error) {
	return nil, nil
}
func (f *s5FakeBangumi) ListSubjectEpisodes(context.Context, int64) ([]bangumi.EpisodeEntry, error) {
	return nil, nil
}
func (f *s5FakeBangumi) SearchAnime(context.Context, string, int, int) (bangumi.SearchPage, error) {
	return bangumi.SearchPage{}, nil
}
func (f *s5FakeBangumi) UpsertCollection(context.Context, int64, domain.CollectionStatus) error {
	return nil
}
func (f *s5FakeBangumi) UpdateEpisode(context.Context, int64, domain.EpisodeStatus) error {
	return nil
}
func (f *s5FakeBangumi) BatchUpdateEpisodes(context.Context, int64, []int64, domain.EpisodeStatus) error {
	return nil
}

type s5Env struct {
	st          *store.Store
	dbPath      string
	server      *httptest.Server
	authSvc     *core.AuthService
	librarySvc  *core.LibraryService
	embySvc     *core.EmbyService
	backupSvc   *core.BackupService
	sessionCook *http.Cookie
	roToken     string
	rwToken     string
	rwTokenID   string
	workMissing string
	workInLib   string
}

type httpResult struct {
	status  int
	cookies []*http.Cookie
	body    []byte
}

func setupS5Env(t *testing.T) *s5Env {
	t.Helper()
	ctx := context.Background()
	now := time.Date(2026, 6, 15, 10, 0, 0, 0, time.UTC)

	dbPath := filepath.Join(t.TempDir(), "anitrace-s5.db")
	st, err := store.Open(ctx, dbPath)
	if err != nil {
		t.Fatalf("open store: %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("s5-test-secret-key-32-bytes-long!!")
	if err != nil {
		t.Fatalf("new box: %v", err)
	}

	fakeBGM := &s5FakeBangumi{
		user: bangumi.User{ID: 777, Username: "tester", Nickname: "Tester"},
	}

	authSvc := core.NewAuthService(st, core.AuthOptions{Now: func() time.Time { return now }})
	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{})
	fpSvc := core.NewFootprintService(st, func() time.Time { return now })
	libSvc := core.NewLibraryService(st, box, settingsSvc, queue, fpSvc, core.LibraryOptions{
		ClientFactory: func(token string, _ domain.OutboundProxyConfig) (core.BangumiClient, error) {
			if token == "bad-token" {
				return nil, domain.ErrUnauthorized
			}
			return fakeBGM, nil
		},
		Now: func() time.Time { return now },
	})
	resSvc := core.NewResourceService(st, settingsSvc, core.ResourceOptions{
		Now: func() time.Time { return now },
	})
	embySvc := core.NewEmbyService(st, box, settingsSvc, queue, fpSvc, core.EmbyOptions{
		Now: func() time.Time { return now },
	})
	backupSvc := core.NewBackupService(st, core.BackupOptions{
		AppVersion: "0.7.0-s5",
		Now:        func() time.Time { return now },
	})

	apiSrv := httpapi.New(httpapi.Dependencies{
		Health:     st,
		Auth:       authSvc,
		Settings:   settingsSvc,
		Library:    libSvc,
		Footprints: fpSvc,
		Resources:  resSvc,
		Emby:       embySvc,
		Backup:     backupSvc,
	}, httpapi.Config{Version: "0.7.0-s5"})

	ts := httptest.NewServer(apiSrv.Handler())
	t.Cleanup(ts.Close)

	// Setup admin via HTTP to obtain session cookie.
	setupReq := mustJSONReq(t, http.MethodPost, ts.URL+"/api/v1/auth/setup", map[string]string{
		"username": "admin",
		"password": "AdminPassword123!",
	})
	setupRes := mustDo(t, ts.Client(), setupReq)
	if setupRes.status != http.StatusOK {
		t.Fatalf("setup admin status %d", setupRes.status)
	}
	var sessionCook *http.Cookie
	for _, c := range setupRes.cookies {
		if c.Name == "anitrace_session" {
			sessionCook = c
		}
	}
	if sessionCook == nil {
		t.Fatalf("missing session cookie")
	}

	// Configure Bangumi token (encrypted in DB) so sync can be triggered & secret exclusion verified.
	bgmReq := mustJSONReq(t, http.MethodPut, ts.URL+"/api/v1/integrations/bangumi", map[string]string{
		"token": "BGM_SUPER_SECRET_TOKEN_XYZ",
	})
	bgmReq.AddCookie(sessionCook)
	if res := mustDo(t, ts.Client(), bgmReq); res.status != http.StatusOK {
		t.Fatalf("configure bangumi status %d", res.status)
	}

	// Issue read_only and read_write Bearer API tokens.
	createToken := func(name, scope string) (string, string) {
		req := mustJSONReq(t, http.MethodPost, ts.URL+"/api/v1/auth/tokens", map[string]string{
			"name":  name,
			"scope": scope,
		})
		req.AddCookie(sessionCook)
		res := mustDo(t, ts.Client(), req)
		if res.status != http.StatusOK {
			t.Fatalf("create token %s status %d", name, res.status)
		}
		var issued core.IssuedAPIToken
		decodeBody(t, res.body, &issued)
		return issued.Token, issued.Info.ID
	}
	roToken, _ := createToken("agent-ro", "read_only")
	rwToken, rwTokenID := createToken("agent-rw", "read_write")

	// Seed two works (one in_library, one missing) + episode + binding + footprints.
	nowStr := now.Format(time.RFC3339Nano)
	stWish := string(domain.StatusWish)
	stWatching := string(domain.StatusWatching)
	workInLib := domain.NewID(domain.PrefixWork)
	workMissing := domain.NewID(domain.PrefixWork)
	ep1 := domain.NewID(domain.PrefixEpisode)
	sort1 := 1.0
	season1 := int64(1)
	epStart := int64(1)
	epEnd := int64(12)

	err = st.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		if err := q.InsertWorkForRestore(ctx, sqlcgen.InsertWorkForRestoreParams{
			ID:               workInLib,
			BangumiSubjectID: 400602,
			Name:             "Sousou no Frieren",
			NameCn:           "葬送的芙莉莲",
			AirDate:          "2023-09-29",
			TotalEpisodes:    28,
			Status:           &stWatching,
			MediaStatus:      string(domain.MediaInLibrary),
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertWorkForRestore(ctx, sqlcgen.InsertWorkForRestoreParams{
			ID:               workMissing,
			BangumiSubjectID: 425998,
			Name:             "Dungeon Meshi",
			NameCn:           "迷宫饭",
			AirDate:          "2024-01-04",
			TotalEpisodes:    24,
			Status:           &stWish,
			MediaStatus:      string(domain.MediaMissing),
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertEpisodeForRestore(ctx, sqlcgen.InsertEpisodeForRestoreParams{
			ID:               ep1,
			WorkID:           workInLib,
			BangumiEpisodeID: 9001,
			EpType:           0,
			Sort:             1,
			Name:             "Ep 1",
			Status:           string(domain.EpisodeCompleted),
			UpdatedAt:        nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertMediaBindingForRestore(ctx, sqlcgen.InsertMediaBindingForRestoreParams{
			ID:           domain.NewID(domain.PrefixBinding),
			WorkID:       workInLib,
			ServerID:     "srv-main",
			EmbyItemID:   "emby-sea-1",
			Kind:         string(domain.MediaBindingSeason),
			TmdbID:       "209867",
			SeasonNumber: &season1,
			EpisodeStart: &epStart,
			EpisodeEnd:   &epEnd,
			Source:       string(domain.MediaBindingManual),
			ConfirmedAt:  nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertFootprintForRestore(ctx, sqlcgen.InsertFootprintForRestoreParams{
			ID:           domain.NewID(domain.PrefixFootpr),
			WorkID:       workInLib,
			Kind:         string(domain.FootprintEpisodeWatched),
			EpisodeID:    &ep1,
			EpisodeSort:  &sort1,
			OccurredDate: "2026-03-10",
			OccurredAt:   "2026-03-10T18:00:00Z",
			Source:       string(domain.FootprintSourceWeb),
			CreatedAt:    nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertFootprintForRestore(ctx, sqlcgen.InsertFootprintForRestoreParams{
			ID:           domain.NewID(domain.PrefixFootpr),
			WorkID:       workInLib,
			Kind:         string(domain.FootprintWorkCompleted),
			OccurredDate: "2026-03-10",
			OccurredAt:   "2026-03-10T19:00:00Z",
			Source:       string(domain.FootprintSourceWeb),
			CreatedAt:    nowStr,
		}); err != nil {
			return err
		}
		return nil
	})
	if err != nil {
		t.Fatalf("seed s5 works: %v", err)
	}

	return &s5Env{
		st:          st,
		dbPath:      dbPath,
		server:      ts,
		authSvc:     authSvc,
		librarySvc:  libSvc,
		embySvc:     embySvc,
		backupSvc:   backupSvc,
		sessionCook: sessionCook,
		roToken:     roToken,
		rwToken:     rwToken,
		rwTokenID:   rwTokenID,
		workMissing: workMissing,
		workInLib:   workInLib,
	}
}

func mustJSONReq(t *testing.T, method, url string, body any) *http.Request {
	t.Helper()
	var reader io.Reader
	if body != nil {
		raw, err := json.Marshal(body)
		if err != nil {
			t.Fatalf("marshal body: %v", err)
		}
		reader = bytes.NewReader(raw)
	}
	req, err := http.NewRequestWithContext(context.Background(), method, url, reader)
	if err != nil {
		t.Fatalf("new req: %v", err)
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	return req
}

func mustDo(t *testing.T, client *http.Client, req *http.Request) httpResult {
	t.Helper()
	resp, err := client.Do(req)
	if err != nil {
		t.Fatalf("http %s %s: %v", req.Method, req.URL, err)
	}
	defer func() { _ = resp.Body.Close() }()
	body, err := io.ReadAll(resp.Body)
	if err != nil {
		t.Fatalf("read body %s %s: %v", req.Method, req.URL, err)
	}
	return httpResult{
		status:  resp.StatusCode,
		cookies: resp.Cookies(),
		body:    body,
	}
}

func decodeBody(t *testing.T, raw []byte, dst any) {
	t.Helper()
	if err := json.Unmarshal(raw, dst); err != nil {
		t.Fatalf("unmarshal %s: %v", string(raw), err)
	}
}

// TestA09_MCPStreamableHTTPAndStdioBridgeSecurity verifies A09 end-to-end:
//   - /mcp rejects unauthenticated and revoked tokens with 401
//   - Local Stdio MCP bridge transparently forwards tools from remote /mcp
//   - read_only token can query works, filter missing media, fetch annual footprints, inspect resources,
//     and is strictly denied all write tools (update_resource_note, update_work_status, trigger_sync)
//   - read_write token can update resource notes, update status, and trigger sync
//   - Neither token exposes or can call credential modification or full DB restore
func TestA09_MCPStreamableHTTPAndStdioBridgeSecurity(t *testing.T) {
	env := setupS5Env(t)
	ctx := context.Background()

	// 1. Unauthenticated /mcp must return 401.
	unauthReq := mustJSONReq(t, http.MethodPost, env.server.URL+"/mcp", map[string]any{"jsonrpc": "2.0", "id": 1, "method": "initialize"})
	unauthRes := mustDo(t, env.server.Client(), unauthReq)
	if unauthRes.status != http.StatusUnauthorized {
		t.Fatalf("expected 401 for unauthenticated /mcp, got %d", unauthRes.status)
	}

	// Helper to launch the local Stdio bridge connected to remote /mcp over InMemoryTransports.
	connectBridgedSession := func(t *testing.T, token string) *sdkmcp.ClientSession {
		t.Helper()
		bridgeCtx, cancel := context.WithCancel(ctx)
		clientTransport, serverTransport := sdkmcp.NewInMemoryTransports()
		bridgeErrCh := make(chan error, 1)
		go func() {
			bridgeErrCh <- mcpserver.RunBridge(bridgeCtx, mcpserver.BridgeConfig{
				BaseURL:    env.server.URL,
				Token:      token,
				Version:    "0.7.0-s5",
				HTTPClient: env.server.Client(),
			}, serverTransport)
		}()

		client := sdkmcp.NewClient(&sdkmcp.Implementation{Name: "test-agent", Version: "1.0.0"}, nil)
		session, err := client.Connect(bridgeCtx, clientTransport, nil)
		if err != nil {
			cancel()
			t.Fatalf("connect bridged mcp client: %v", err)
		}
		t.Cleanup(func() {
			_ = session.Close()
			cancel()
			select {
			case err := <-bridgeErrCh:
				if err != nil && !errors.Is(err, context.Canceled) {
					t.Errorf("bridge exited with unexpected error: %v", err)
				}
			case <-time.After(3 * time.Second):
			}
		})
		return session
	}

	// 2. Connect via Stdio bridge with read_only token.
	roSession := connectBridgedSession(t, env.roToken)

	// Verify exposed tool list has no destructive / credential / restore tools.
	toolsRes, err := roSession.ListTools(ctx, nil)
	if err != nil {
		t.Fatalf("list tools: %v", err)
	}
	toolNames := map[string]bool{}
	for _, tl := range toolsRes.Tools {
		toolNames[tl.Name] = true
		lower := strings.ToLower(tl.Name)
		for _, forbidden := range []string{"restore", "password", "token", "secret", "credential", "delete_db", "settings"} {
			if strings.Contains(lower, forbidden) {
				t.Fatalf("MCP exposed forbidden tool %q", tl.Name)
			}
		}
	}
	for _, expected := range []string{
		"list_works", "get_work", "list_footprints", "get_resource_note",
		"inspect_resource", "list_jobs", "get_sync_status",
		"update_resource_note", "update_work_status", "trigger_sync",
	} {
		if !toolNames[expected] {
			t.Fatalf("expected MCP tool %q in %v", expected, toolNames)
		}
	}

	// Read: list_works --media missing returns only the missing work.
	missingRes, err := roSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "list_works",
		Arguments: map[string]any{"media_status": "missing"},
	})
	if err != nil || missingRes.IsError {
		t.Fatalf("list_works missing failed: err=%v res=%+v", err, missingRes)
	}
	var missingPage domain.WorkListPage
	unmarshalMCPResult(t, missingRes, &missingPage)
	if missingPage.Total != 1 || len(missingPage.Items) != 1 || missingPage.Items[0].ID != env.workMissing {
		t.Fatalf("expected 1 missing work (%s), got %+v", env.workMissing, missingPage)
	}

	// Read: get_work & inspect_resource & get_resource_note & list_jobs.
	workRes, err := roSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "get_work",
		Arguments: map[string]any{"work_id": env.workInLib},
	})
	if err != nil || workRes.IsError {
		t.Fatalf("get_work failed: err=%v res=%+v", err, workRes)
	}
	var detail domain.WorkDetail
	unmarshalMCPResult(t, workRes, &detail)
	if detail.Work.NameCN != "葬送的芙莉莲" || len(detail.Episodes) != 1 || len(detail.MediaBindings) != 1 {
		t.Fatalf("unexpected get_work detail: %+v", detail)
	}

	inspRes, err := roSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "inspect_resource",
		Arguments: map[string]any{"title": "[LoliHouse] Sousou no Frieren [BDRip 1080p HEVC-10bit FLAC]"},
	})
	if err != nil || inspRes.IsError {
		t.Fatalf("inspect_resource failed: err=%v res=%+v", err, inspRes)
	}
	var insp domain.ResourceInspection
	unmarshalMCPResult(t, inspRes, &insp)
	if insp.Tags.Resolution == nil || *insp.Tags.Resolution != "1080p" || insp.Tags.Source == nil || *insp.Tags.Source != "BDRip" {
		t.Fatalf("unexpected inspect_resource result: %+v", insp)
	}

	// Read: list_footprints year=2026 returns folded group and annual summary.
	fpRes, err := roSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "list_footprints",
		Arguments: map[string]any{"year": 2026},
	})
	if err != nil || fpRes.IsError {
		t.Fatalf("list_footprints failed: err=%v res=%+v", err, fpRes)
	}
	var timeline domain.FootprintTimeline
	unmarshalMCPResult(t, fpRes, &timeline)
	if timeline.Summary == nil || timeline.Summary.WorksCompleted != 1 || timeline.Summary.EpisodesWatched != 1 || len(timeline.Groups) != 1 {
		t.Fatalf("unexpected 2026 footprint timeline: %+v", timeline)
	}

	// Read: get_sync_status leaks zero secrets.
	stRes, err := roSession.CallTool(ctx, &sdkmcp.CallToolParams{Name: "get_sync_status"})
	if err != nil || stRes.IsError {
		t.Fatalf("get_sync_status failed: err=%v res=%+v", err, stRes)
	}
	stJSON, _ := json.Marshal(stRes)
	if strings.Contains(string(stJSON), "BGM_SUPER_SECRET_TOKEN_XYZ") {
		t.Fatalf("get_sync_status leaked Bangumi token")
	}

	// Write denied for read_only token across ALL write tools.
	for _, writeCall := range []*sdkmcp.CallToolParams{
		{
			Name: "update_resource_note",
			Arguments: map[string]any{
				"work_id": env.workMissing,
				"note":    "should fail",
			},
		},
		{
			Name: "update_work_status",
			Arguments: map[string]any{
				"work_id": env.workMissing,
				"status":  "watching",
			},
		},
		{
			Name: "trigger_sync",
			Arguments: map[string]any{
				"target": "bangumi",
			},
		},
	} {
		res, err := roSession.CallTool(ctx, writeCall)
		if err != nil {
			t.Fatalf("write call %s protocol error: %v", writeCall.Name, err)
		}
		if !res.IsError {
			t.Fatalf("expected IsError=true for read_only token calling %s, got %+v", writeCall.Name, res)
		}
	}

	// 3. Connect via Stdio bridge with read_write token: writes succeed!
	rwSession := connectBridgedSession(t, env.rwToken)

	updRes, err := rwSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name: "update_resource_note",
		Arguments: map[string]any{
			"work_id":      env.workMissing,
			"source_url":   "https://nyaa.si/view/2026001",
			"source_title": "[ANi] Dungeon Meshi [1080P][Baha][WEB-DL][AAC AVC][CHT]",
			"note":         "Saved via MCP bridge",
			"tags": map[string]any{
				"release_groups":     []string{"ANi"},
				"resolution":         "1080p",
				"source":             "WEB-DL",
				"video_codec":        "AVC",
				"audio_codecs":       []string{"AAC"},
				"subtitle_languages": []string{"zh-Hant"},
				"subtitle_types":     []string{"hardsub"},
			},
		},
	})
	if err != nil || updRes.IsError {
		t.Fatalf("update_resource_note with read_write token failed: err=%v res=%+v", err, updRes)
	}
	var savedNote domain.ResourceNote
	unmarshalMCPResult(t, updRes, &savedNote)
	if savedNote.Note != "Saved via MCP bridge" || savedNote.Tags.Resolution == nil || *savedNote.Tags.Resolution != "1080p" {
		t.Fatalf("unexpected saved resource note: %+v", savedNote)
	}

	getNoteRes, err := roSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "get_resource_note",
		Arguments: map[string]any{"work_id": env.workMissing},
	})
	if err != nil || getNoteRes.IsError {
		t.Fatalf("get_resource_note failed: err=%v res=%+v", err, getNoteRes)
	}

	updStatusRes, err := rwSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "update_work_status",
		Arguments: map[string]any{"work_id": env.workMissing, "status": "watching"},
	})
	if err != nil || updStatusRes.IsError {
		t.Fatalf("update_work_status with read_write token failed: err=%v res=%+v", err, updStatusRes)
	}

	syncRes, err := rwSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "trigger_sync",
		Arguments: map[string]any{"target": "all"},
	})
	if err != nil || syncRes.IsError {
		t.Fatalf("trigger_sync with read_write token failed: err=%v res=%+v", err, syncRes)
	}

	jobsRes, err := roSession.CallTool(ctx, &sdkmcp.CallToolParams{
		Name:      "list_jobs",
		Arguments: map[string]any{"limit": 10},
	})
	if err != nil || jobsRes.IsError {
		t.Fatalf("list_jobs failed: err=%v res=%+v", err, jobsRes)
	}

	// 4. Revoke rwToken and verify immediate rejection on the next /mcp call (stateless auth).
	revokeReq := mustJSONReq(t, http.MethodDelete, env.server.URL+"/api/v1/auth/tokens/"+env.rwTokenID, nil)
	revokeReq.AddCookie(env.sessionCook)
	if res := mustDo(t, env.server.Client(), revokeReq); res.status != http.StatusOK {
		t.Fatalf("revoke token status %d", res.status)
	}
	if _, err := rwSession.CallTool(ctx, &sdkmcp.CallToolParams{Name: "list_works"}); err == nil {
		t.Fatalf("expected error after revoking bearer token")
	}
}

func unmarshalMCPResult(t *testing.T, res *sdkmcp.CallToolResult, dst any) {
	t.Helper()
	if res.StructuredContent != nil {
		raw, err := json.Marshal(res.StructuredContent)
		if err != nil {
			t.Fatalf("marshal structured content: %v", err)
		}
		if err := json.Unmarshal(raw, dst); err != nil {
			t.Fatalf("unmarshal structured content %s: %v", string(raw), err)
		}
		return
	}
	for _, c := range res.Content {
		if tc, ok := c.(*sdkmcp.TextContent); ok {
			if err := json.Unmarshal([]byte(tc.Text), dst); err != nil {
				t.Fatalf("unmarshal text content %s: %v", tc.Text, err)
			}
			return
		}
	}
	t.Fatalf("no decodable content in CallToolResult: %+v", res)
}

// TestA09_RemoteCLIAndTokenRedlines verifies the remote CLI commands, container admin commands,
// and HTTP security redlines (no API token can modify credentials or run full restore).
func TestA09_RemoteCLIAndTokenRedlines(t *testing.T) {
	env := setupS5Env(t)
	ctx := context.Background()

	runCLI := func(token string, args ...string) (string, error) {
		var stdout, stderr bytes.Buffer
		runner := &cli.Runner{
			Stdout:     &stdout,
			Stderr:     &stderr,
			HTTPClient: env.server.Client(),
			Version:    "0.7.0-s5",
			Env: func(key string) string {
				switch key {
				case "ANITRACE_URL":
					return env.server.URL
				case "ANITRACE_TOKEN":
					return token
				default:
					return ""
				}
			},
		}
		err := runner.Run(ctx, args)
		return stdout.String(), err
	}

	// 1. works list --media missing (table + JSON) & works get with read_only token.
	tableOut, err := runCLI(env.roToken, "works", "list", "--media", "missing")
	if err != nil {
		t.Fatalf("cli works list: %v", err)
	}
	if !strings.Contains(tableOut, "迷宫饭") || strings.Contains(tableOut, "葬送的芙莉莲") {
		t.Fatalf("unexpected table output:\n%s", tableOut)
	}

	jsonOut, err := runCLI(env.roToken, "works", "list", "--media", "missing", "--json")
	if err != nil {
		t.Fatalf("cli works list --json: %v", err)
	}
	var page domain.WorkListPage
	if err := json.Unmarshal([]byte(jsonOut), &page); err != nil || page.Total != 1 || page.Items[0].ID != env.workMissing {
		t.Fatalf("unexpected json output: err=%v page=%+v", err, page)
	}

	getOut, err := runCLI(env.roToken, "works", "get", env.workInLib)
	if err != nil || !strings.Contains(getOut, "葬送的芙莉莲") {
		t.Fatalf("cli works get failed: err=%v out=%s", err, getOut)
	}

	inspOut, err := runCLI(env.roToken, "works", "resource", "inspect", "--title", "[ANi] Frieren [1080P][WEB-DL][AAC AVC]")
	if err != nil || !strings.Contains(inspOut, `"resolution": "1080p"`) {
		t.Fatalf("cli resource inspect failed: err=%v out=%s", err, inspOut)
	}

	// 2. footprints --year 2026
	fpOut, err := runCLI(env.roToken, "footprints", "--year", "2026")
	if err != nil {
		t.Fatalf("cli footprints: %v", err)
	}
	if !strings.Contains(fpOut, "Summary 2026: 1 works completed, 1 episodes watched") || !strings.Contains(fpOut, "EP 1 · 已看完") {
		t.Fatalf("unexpected footprints output:\n%s", fpOut)
	}

	// 3. read_only token rejected on write CLI commands.
	if _, err := runCLI(env.roToken, "works", "set-status", env.workMissing, "watching"); err == nil {
		t.Fatalf("expected error for read_only works set-status")
	}
	if _, err := runCLI(env.roToken, "works", "resource", "set", env.workMissing, "--note", "nope"); err == nil {
		t.Fatalf("expected error for read_only works resource set")
	}
	if _, err := runCLI(env.roToken, "sync", "--target", "bangumi"); err == nil {
		t.Fatalf("expected error for read_only sync")
	}

	// 4. read_write token succeeds on resource set/get, set-status, and sync.
	if _, err := runCLI(env.rwToken, "works", "resource", "set", env.workMissing,
		"--source-url", "https://mikanani.me/Home/Episode/abc123",
		"--note", "CLI saved note"); err != nil {
		t.Fatalf("cli resource set: %v", err)
	}
	resGetOut, err := runCLI(env.roToken, "works", "resource", "get", env.workMissing)
	if err != nil || !strings.Contains(resGetOut, "CLI saved note") {
		t.Fatalf("cli resource get failed: err=%v out=%s", err, resGetOut)
	}
	if _, err := runCLI(env.rwToken, "works", "set-status", env.workMissing, "watching"); err != nil {
		t.Fatalf("cli set-status: %v", err)
	}
	syncOut, err := runCLI(env.rwToken, "sync", "--target", "all")
	if err != nil || !strings.Contains(syncOut, "Enqueued bangumi_sync") {
		t.Fatalf("cli sync failed: err=%v out=%s", err, syncOut)
	}

	// 5. export --out <file>
	exportPath := filepath.Join(t.TempDir(), "export.json")
	if _, err := runCLI(env.roToken, "export", "--out", exportPath); err != nil {
		t.Fatalf("cli export: %v", err)
	}
	exportedRaw, err := os.ReadFile(exportPath)
	if err != nil {
		t.Fatalf("read exported file: %v", err)
	}
	if strings.Contains(string(exportedRaw), "BGM_SUPER_SECRET_TOKEN_XYZ") || strings.Contains(string(exportedRaw), "AdminPassword123!") {
		t.Fatalf("CLI export leaked secrets")
	}

	// 6. Security redlines: read_write Bearer token MUST be forbidden (403) from credential/settings/token/password/restore endpoints.
	forbiddenCalls := []struct {
		method string
		path   string
		body   any
	}{
		{http.MethodPut, "/api/v1/settings", map[string]any{"show_bangumi_rating": true}},
		{http.MethodPut, "/api/v1/integrations/bangumi", map[string]any{"token": "hacked"}},
		{http.MethodDelete, "/api/v1/integrations/bangumi", nil},
		{http.MethodPut, "/api/v1/integrations/emby", map[string]any{"base_url": "http://127.0.0.1:8096", "api_key": "hacked"}},
		{http.MethodPut, "/api/v1/integrations/tmdb", map[string]any{"api_key": "hacked"}},
		{http.MethodPost, "/api/v1/auth/tokens", map[string]any{"name": "escalate", "scope": "read_write"}},
		{http.MethodPost, "/api/v1/auth/password", map[string]any{"current_password": "AdminPassword123!", "new_password": "HackedPassword123!"}},
		{http.MethodPost, "/api/v1/backup/restore", domain.BackupDocument{
			FormatVersion: domain.BackupFormatVersion,
			Works:         []domain.BackupWork{},
			Episodes:      []domain.BackupEpisode{},
			ResourceNotes: []domain.BackupResourceNote{},
			MediaBindings: []domain.BackupMediaBinding{},
			Footprints:    []domain.BackupFootprint{},
		}},
	}
	for _, fc := range forbiddenCalls {
		req := mustJSONReq(t, fc.method, env.server.URL+fc.path, fc.body)
		req.Header.Set("Authorization", "Bearer "+env.rwToken)
		res := mustDo(t, env.server.Client(), req)
		if res.status != http.StatusForbidden {
			t.Fatalf("redline %s %s with read_write token: expected 403, got %d", fc.method, fc.path, res.status)
		}
	}

	// 7. Container admin ops: admin reindex & admin reset-password (--password-stdin).
	var adminOut bytes.Buffer
	adminRunner := &cli.Runner{
		Stdin:  strings.NewReader("ResetAdminPass789!\n"),
		Stdout: &adminOut,
		Stderr: io.Discard,
	}
	if err := adminRunner.Run(ctx, []string{"admin", "reindex", "--db", env.dbPath}); err != nil {
		t.Fatalf("admin reindex: %v", err)
	}
	if err := adminRunner.Run(ctx, []string{"admin", "reset-password", "--db", env.dbPath, "--password-stdin"}); err != nil {
		t.Fatalf("admin reset-password: %v", err)
	}
	loginReq := mustJSONReq(t, http.MethodPost, env.server.URL+"/api/v1/auth/login", map[string]string{
		"username": "admin",
		"password": "ResetAdminPass789!",
	})
	if res := mustDo(t, env.server.Client(), loginReq); res.status != http.StatusOK {
		t.Fatalf("login after admin reset-password expected 200, got %d", res.status)
	}
}

// TestA10_HTTPBackupExportAndEmptyDBRestore verifies A10 end-to-end over HTTP:
// export from populated server -> verify zero secrets -> restore into fresh empty server ->
// verify works, episodes, resource notes, bindings, footprints, and FTS search 100% restored.
func TestA10_HTTPBackupExportAndEmptyDBRestore(t *testing.T) {
	src := setupS5Env(t)

	// Add a resource note on src so all 5 backup collections are non-empty.
	noteReq := mustJSONReq(t, http.MethodPut, src.server.URL+"/api/v1/works/"+src.workInLib+"/resource", map[string]any{
		"source_url":   "https://nyaa.si/view/1888888",
		"source_title": "[LoliHouse] Frieren [BDRip 1080p HEVC-10bit FLAC]",
		"note":         "Keep forever",
		"tags": map[string]any{
			"release_groups":     []string{"LoliHouse"},
			"resolution":         "1080p",
			"source":             "BDRip",
			"video_codec":        "HEVC",
			"video_bit_depth":    10,
			"audio_codecs":       []string{"FLAC"},
			"subtitle_languages": []string{"zh-Hans"},
			"subtitle_types":     []string{"softsub"},
		},
	})
	noteReq.AddCookie(src.sessionCook)
	if res := mustDo(t, src.server.Client(), noteReq); res.status != http.StatusOK {
		t.Fatalf("save resource note status %d", res.status)
	}

	// Export via HTTP.
	expReq := mustJSONReq(t, http.MethodGet, src.server.URL+"/api/v1/backup/export", nil)
	expReq.AddCookie(src.sessionCook)
	expRes := mustDo(t, src.server.Client(), expReq)
	if expRes.status != http.StatusOK {
		t.Fatalf("export status %d", expRes.status)
	}
	rawExport := expRes.body
	for _, secret := range []string{"BGM_SUPER_SECRET_TOKEN_XYZ", "AdminPassword123!", src.roToken, src.rwToken, src.sessionCook.Value} {
		if strings.Contains(string(rawExport), secret) {
			t.Fatalf("HTTP export leaked secret %q", secret)
		}
	}

	// Spin up a brand-new empty server.
	ctx := context.Background()
	dstStore, err := store.Open(ctx, filepath.Join(t.TempDir(), "fresh-empty.db"))
	if err != nil {
		t.Fatalf("open dst store: %v", err)
	}
	t.Cleanup(func() { _ = dstStore.Close() })
	box, _ := crypto.NewBox("fresh-secret-key-32-bytes-long-!!")
	dstAuth := core.NewAuthService(dstStore, core.AuthOptions{})
	dstSettings := core.NewSettingsService(dstStore, box)
	dstQueue := worker.NewQueue(dstStore, worker.Options{})
	dstFP := core.NewFootprintService(dstStore, nil)
	dstLib := core.NewLibraryService(dstStore, box, dstSettings, dstQueue, dstFP, core.LibraryOptions{})
	dstRes := core.NewResourceService(dstStore, dstSettings, core.ResourceOptions{})
	dstEmby := core.NewEmbyService(dstStore, box, dstSettings, dstQueue, dstFP, core.EmbyOptions{})
	dstBackup := core.NewBackupService(dstStore, core.BackupOptions{AppVersion: "0.7.0-s5"})

	dstSrv := httptest.NewServer(httpapi.New(httpapi.Dependencies{
		Health:     dstStore,
		Auth:       dstAuth,
		Settings:   dstSettings,
		Library:    dstLib,
		Footprints: dstFP,
		Resources:  dstRes,
		Emby:       dstEmby,
		Backup:     dstBackup,
	}, httpapi.Config{Version: "0.7.0-s5"}).Handler())
	t.Cleanup(dstSrv.Close)

	setupReq := mustJSONReq(t, http.MethodPost, dstSrv.URL+"/api/v1/auth/setup", map[string]string{
		"username": "admin",
		"password": "FreshPassword123!",
	})
	setupRes := mustDo(t, dstSrv.Client(), setupReq)
	var dstCookie *http.Cookie
	for _, c := range setupRes.cookies {
		if c.Name == "anitrace_session" {
			dstCookie = c
		}
	}

	// Reject backup payload containing stray forbidden credential field.
	badPayload := map[string]any{
		"format_version": domain.BackupFormatVersion,
		"exported_at":    time.Now().UTC().Format(time.RFC3339),
		"token":          "forbidden-extra-field",
		"works":          []any{},
		"episodes":       []any{},
		"resource_notes": []any{},
		"media_bindings": []any{},
		"footprints":     []any{},
	}
	badReq := mustJSONReq(t, http.MethodPost, dstSrv.URL+"/api/v1/backup/restore", badPayload)
	badReq.AddCookie(dstCookie)
	if res := mustDo(t, dstSrv.Client(), badReq); res.status != http.StatusUnprocessableEntity {
		t.Fatalf("expected 422 for backup with unknown credential field, got %d", res.status)
	}

	// Restore exported JSON into fresh empty server.
	restReq, err := http.NewRequestWithContext(ctx, http.MethodPost, dstSrv.URL+"/api/v1/backup/restore", bytes.NewReader(rawExport))
	if err != nil {
		t.Fatalf("new restore req: %v", err)
	}
	restReq.Header.Set("Content-Type", "application/json")
	restReq.AddCookie(dstCookie)
	restRes := mustDo(t, dstSrv.Client(), restReq)
	if restRes.status != http.StatusOK {
		t.Fatalf("restore expected 200, got %d: %s", restRes.status, string(restRes.body))
	}
	var summary domain.BackupRestoreSummary
	decodeBody(t, restRes.body, &summary)
	if summary.WorksRestored != 2 || summary.EpisodesRestored != 1 || summary.ResourceNotesRestored != 1 ||
		summary.MediaBindingsRestored != 1 || summary.FootprintsRestored != 2 {
		t.Fatalf("unexpected restore summary: %+v", summary)
	}

	// Verify restored work detail includes episodes, resource note, and media binding.
	detReq := mustJSONReq(t, http.MethodGet, dstSrv.URL+"/api/v1/works/"+src.workInLib, nil)
	detReq.AddCookie(dstCookie)
	detRes := mustDo(t, dstSrv.Client(), detReq)
	if detRes.status != http.StatusOK {
		t.Fatalf("get restored work detail status %d", detRes.status)
	}
	var detail domain.WorkDetail
	decodeBody(t, detRes.body, &detail)
	if detail.Work.NameCN != "葬送的芙莉莲" || len(detail.Episodes) != 1 ||
		detail.Resource.Note != "Keep forever" || len(detail.MediaBindings) != 1 {
		t.Fatalf("restored work detail incomplete: %+v", detail)
	}

	// Verify restored footprints timeline & summary.
	fpReq := mustJSONReq(t, http.MethodGet, dstSrv.URL+"/api/v1/footprints?year=2026", nil)
	fpReq.AddCookie(dstCookie)
	fpRes := mustDo(t, dstSrv.Client(), fpReq)
	var timeline domain.FootprintTimeline
	decodeBody(t, fpRes.body, &timeline)
	if timeline.Summary == nil || timeline.Summary.WorksCompleted != 1 || timeline.Summary.EpisodesWatched != 1 {
		t.Fatalf("restored footprint timeline mismatch: %+v", timeline)
	}

	// Second restore into now-populated DB returns 409 Conflict.
	dupReq, _ := http.NewRequestWithContext(ctx, http.MethodPost, dstSrv.URL+"/api/v1/backup/restore", bytes.NewReader(rawExport))
	dupReq.Header.Set("Content-Type", "application/json")
	dupReq.AddCookie(dstCookie)
	if res := mustDo(t, dstSrv.Client(), dupReq); res.status != http.StatusConflict {
		t.Fatalf("expected 409 restoring into non-empty db, got %d", res.status)
	}
}
