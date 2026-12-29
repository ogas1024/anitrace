package core_test

import (
	"context"
	"errors"
	"fmt"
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
	"github.com/ogas1024/anitrace/internal/worker"
)

type fakeEmbyClient struct {
	mu           sync.Mutex
	serverInfo   emby.ServerInfo
	libraries    []emby.LibraryFolder
	users        []emby.User
	snapshot     []emby.Item
	playedItems  []emby.Item
	failSnapshot error
}

func (f *fakeEmbyClient) GetServerInfo(_ context.Context) (emby.ServerInfo, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.failSnapshot != nil {
		return emby.ServerInfo{}, f.failSnapshot
	}
	return f.serverInfo, nil
}

func (f *fakeEmbyClient) ListLibraries(_ context.Context) ([]emby.LibraryFolder, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]emby.LibraryFolder(nil), f.libraries...), nil
}

func (f *fakeEmbyClient) ListUsers(_ context.Context) ([]emby.User, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]emby.User(nil), f.users...), nil
}

func (f *fakeEmbyClient) ListLibrarySnapshot(_ context.Context, _ string, _ []string) ([]emby.Item, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.failSnapshot != nil {
		return nil, f.failSnapshot
	}
	return append([]emby.Item(nil), f.snapshot...), nil
}

func (f *fakeEmbyClient) ListUserPlayedItems(_ context.Context, _, _ string, _ []string) ([]emby.Item, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]emby.Item(nil), f.playedItems...), nil
}

type fakeTMDBClient struct {
	results map[string][]tmdb.SearchResult
}

func (f *fakeTMDBClient) Validate(_ context.Context) error { return nil }

func (f *fakeTMDBClient) SearchMulti(_ context.Context, query string) (tmdb.SearchPage, error) {
	return tmdb.SearchPage{
		Page:       1,
		TotalPages: 1,
		Results:    f.results[query],
	}, nil
}

type recordingBangumiClient struct {
	mu              sync.Mutex
	collectionCalls []struct {
		subjectID int64
		status    domain.CollectionStatus
	}
	episodeCalls []struct {
		episodeID int64
		status    domain.EpisodeStatus
	}
}

func (r *recordingBangumiClient) GetMe(_ context.Context) (bangumi.User, error) {
	return bangumi.User{ID: 1, Username: "ogas", Nickname: "Ogas"}, nil
}
func (r *recordingBangumiClient) ListAllAnimeCollections(_ context.Context, _ string) ([]bangumi.CollectionEntry, error) {
	return nil, nil
}
func (r *recordingBangumiClient) GetSubject(_ context.Context, _ int64) (bangumi.Subject, error) {
	return bangumi.Subject{}, nil
}
func (r *recordingBangumiClient) ListUserSubjectEpisodes(_ context.Context, _ int64) ([]bangumi.EpisodeEntry, error) {
	return nil, nil
}
func (r *recordingBangumiClient) ListSubjectEpisodes(_ context.Context, _ int64) ([]bangumi.EpisodeEntry, error) {
	return nil, nil
}
func (r *recordingBangumiClient) SearchAnime(_ context.Context, _ string, _, _ int) (bangumi.SearchPage, error) {
	return bangumi.SearchPage{}, nil
}
func (r *recordingBangumiClient) UpsertCollection(_ context.Context, subjectID int64, status domain.CollectionStatus) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.collectionCalls = append(r.collectionCalls, struct {
		subjectID int64
		status    domain.CollectionStatus
	}{subjectID: subjectID, status: status})
	return nil
}
func (r *recordingBangumiClient) UpdateEpisode(_ context.Context, episodeID int64, status domain.EpisodeStatus) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.episodeCalls = append(r.episodeCalls, struct {
		episodeID int64
		status    domain.EpisodeStatus
	}{episodeID: episodeID, status: status})
	return nil
}
func (r *recordingBangumiClient) BatchUpdateEpisodes(_ context.Context, _ int64, _ []int64, _ domain.EpisodeStatus) error {
	return nil
}

func intPtr(v int) *int       { return &v }
func int64Ptr(v int64) *int64 { return &v }
func boolPtr(v bool) *bool    { return &v }

func setupEmbyTestEnv(
	t *testing.T,
	fakeEmby *fakeEmbyClient,
	fakeTMDB *fakeTMDBClient,
	mapEntries map[int64]mapping.Target,
) (*store.Store, *worker.Queue, *core.LibraryService, *core.FootprintService, *core.EmbyService, *recordingBangumiClient) {
	t.Helper()
	ctx := context.Background()
	dbPath := filepath.Join(t.TempDir(), "emby.db")
	st, err := store.Open(ctx, dbPath)
	if err != nil {
		t.Fatalf("store.Open: %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("emby-core-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox: %v", err)
	}
	nowFn := func() time.Time { return time.Date(2026, 6, 15, 10, 0, 0, 0, time.UTC) }

	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{Now: nowFn})
	fpSvc := core.NewFootprintService(st, nowFn)
	bgmRec := &recordingBangumiClient{}
	libSvc := core.NewLibraryService(st, box, settingsSvc, queue, fpSvc, core.LibraryOptions{
		Now: nowFn,
		ClientFactory: func(_ string, _ domain.OutboundProxyConfig) (core.BangumiClient, error) {
			return bgmRec, nil
		},
	})
	// Configure Bangumi so bangumi_write worker jobs succeed.
	sessionPrincipal := domain.Principal{Kind: "session", UserID: "adm_1", Username: "admin", Scope: domain.ScopeReadWrite}
	if _, err := libSvc.ConfigureBangumi(ctx, sessionPrincipal, "bgm-test-token"); err != nil {
		t.Fatalf("ConfigureBangumi: %v", err)
	}
	// Drain initial bangumi_sync job.
	for {
		ok, _ := queue.ProcessOne(ctx)
		if !ok {
			break
		}
	}

	embySvc := core.NewEmbyService(st, box, settingsSvc, queue, fpSvc, core.EmbyOptions{
		Now:          nowFn,
		MappingTable: mapping.NewTable(mapEntries),
		EmbyClientFactory: func(_, _ string) (core.EmbyClient, error) {
			return fakeEmby, nil
		},
		TMDBClientFactory: func(_ string, _ domain.OutboundProxyConfig) (core.TMDBClient, error) {
			return fakeTMDB, nil
		},
	})
	return st, queue, libSvc, fpSvc, embySvc, bgmRec
}

func seedWorkWithEpisodes(
	t *testing.T,
	st *store.Store,
	subjectID int64,
	name, nameCN, airDate string,
	status domain.CollectionStatus,
	epStartSort int,
	epDates []string,
) (sqlcgen.Work, []sqlcgen.Episode) {
	t.Helper()
	ctx := context.Background()
	nowStr := time.Date(2026, 6, 1, 0, 0, 0, 0, time.UTC).Format(time.RFC3339Nano)
	stStr := string(status)
	var work sqlcgen.Work
	var eps []sqlcgen.Episode
	err := st.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		w, err := q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
			ID:               domain.NewID(domain.PrefixWork),
			BangumiSubjectID: subjectID,
			Name:             name,
			NameCn:           nameCN,
			AirDate:          airDate,
			TotalEpisodes:    int64(len(epDates)),
			Status:           &stStr,
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		})
		if err != nil {
			return err
		}
		work = w
		for i, dt := range epDates {
			ep, err := q.UpsertEpisode(ctx, sqlcgen.UpsertEpisodeParams{
				ID:               domain.NewID(domain.PrefixEpisode),
				WorkID:           w.ID,
				BangumiEpisodeID: subjectID*1000 + int64(i+1),
				EpType:           0,
				Sort:             float64(epStartSort + i),
				Name:             fmt.Sprintf("Ep %d", epStartSort+i),
				AirDate:          dt,
				Status:           string(domain.EpisodeUncollected),
				UpdatedAt:        nowStr,
			})
			if err != nil {
				return err
			}
			eps = append(eps, ep)
		}
		return nil
	})
	if err != nil {
		t.Fatalf("seedWorkWithEpisodes: %v", err)
	}
	return work, eps
}

func makeWeeklyDates(startISO string, count int) []string {
	t0, _ := time.Parse("2006-01-02", startISO)
	out := make([]string, count)
	for i := 0; i < count; i++ {
		out[i] = t0.AddDate(0, 0, i*7).Format("2006-01-02")
	}
	return out
}

// TestEmbySyncAndMissingFilterA06 verifies A06: encrypted config, Emby library snapshot sync,
// instant SQL filtering for missing ("未入库") wish works, and unknown status on sync failure.
func TestEmbySyncAndMissingFilterA06(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	session := domain.Principal{Kind: "session", UserID: "adm_1", Username: "admin", Scope: domain.ScopeReadWrite}

	fakeEmby := &fakeEmbyClient{
		serverInfo: emby.ServerInfo{ID: "srv-home", ServerName: "Home Emby"},
		libraries:  []emby.LibraryFolder{{ID: "lib-1", Name: "Anime"}},
		snapshot: []emby.Item{
			{
				ID: "mv-1", Name: "Spirited Away", Type: "Movie", ServerID: "srv-home",
				PremiereDate: "2001-07-20", ProviderIDs: map[string]string{"tmdb": "129"},
				LocationType: "Remote",
			},
		},
	}

	st, queue, libSvc, _, embySvc, _ := setupEmbyTestEnv(t, fakeEmby, &fakeTMDBClient{}, map[int64]mapping.Target{
		1001: {Kind: "movie", ID: "129"},
		1002: {Kind: "movie", ID: "99999"},
	})

	wInLib, _ := seedWorkWithEpisodes(t, st, 1001, "Sen to Chihiro", "千与千寻", "2001-07-20", domain.StatusWish, 1, []string{"2001-07-20"})
	wMissing, _ := seedWorkWithEpisodes(t, st, 1002, "Unowned Anime", "未入库动画", "2025-01-01", domain.StatusWish, 1, []string{"2025-01-01"})

	const rawAPIKey = "super-secret-emby-api-key-xyz"
	cfgStatus, err := embySvc.ConfigureEmby(ctx, session, core.ConfigureEmbyInput{
		BaseURL:    "http://emby:8096",
		APIKey:     rawAPIKey,
		LibraryIDs: []string{"lib-1"},
	})
	if err != nil {
		t.Fatalf("ConfigureEmby: %v", err)
	}
	if !cfgStatus.Connected || !cfgStatus.HasWebhookSecret || cfgStatus.WebhookSecret == "" {
		t.Fatalf("unexpected initial config status: %+v", cfgStatus)
	}

	// Verify API key and webhook secret are encrypted at rest in app_settings.
	row, err := st.Reader().GetSetting(ctx, "emby_config")
	if err != nil {
		t.Fatalf("GetSetting emby_config: %v", err)
	}
	if strings.Contains(row.ValueJson, rawAPIKey) || strings.Contains(row.ValueJson, cfgStatus.WebhookSecret) {
		t.Fatalf("plaintext secret leaked in app_settings: %s", row.ValueJson)
	}

	// Process queued emby_sync job.
	for {
		ok, err := queue.ProcessOne(ctx)
		if err != nil {
			t.Fatalf("queue.ProcessOne: %v", err)
		}
		if !ok {
			break
		}
	}

	// Query collection wall filtered by status=wish & media_status=missing.
	wishStatus := domain.StatusWish
	missingStatus := domain.MediaMissing
	page, err := libSvc.ListWorks(ctx, core.ListWorksFilter{
		Status:      &wishStatus,
		MediaStatus: &missingStatus,
	})
	if err != nil {
		t.Fatalf("ListWorks(missing): %v", err)
	}
	if page.Total != 1 || len(page.Items) != 1 || page.Items[0].ID != wMissing.ID {
		t.Fatalf("expected only %s in missing wish list, got %+v", wMissing.ID, page.Items)
	}

	inLibStatus := domain.MediaInLibrary
	pageInLib, err := libSvc.ListWorks(ctx, core.ListWorksFilter{
		Status:      &wishStatus,
		MediaStatus: &inLibStatus,
	})
	if err != nil || pageInLib.Total != 1 || pageInLib.Items[0].ID != wInLib.ID {
		t.Fatalf("expected only %s in in_library list, got %+v (err=%v)", wInLib.ID, pageInLib.Items, err)
	}

	// Verify sync failure marks works unknown (not missing!) while preserving bindings.
	fakeEmby.failSnapshot = errors.New("emby intranet unreachable")
	if _, err := embySvc.SyncLibrarySnapshot(ctx); err == nil {
		t.Fatalf("expected SyncLibrarySnapshot to fail when Emby is unreachable")
	}
	unknownStatus := domain.MediaUnknown
	pageUnknown, err := libSvc.ListWorks(ctx, core.ListWorksFilter{MediaStatus: &unknownStatus})
	if err != nil || pageUnknown.Total != 2 {
		t.Fatalf("expected both works unknown after sync failure, got total=%d err=%v", pageUnknown.Total, err)
	}
}

// TestThreeTierMatchingSplitCourAndManualPreservationA07 verifies A07:
//   - L1 built-in mapping + ±14-day majority episode anchor voting splitting 1 Emby Season into 2 Bangumi parts
//     (including continuous Bangumi numbering, missing dates, and early screening shift)
//   - L2 optional TMDB API lookup & title suffix stripping fallback
//   - L3 visual manual binding to Season 00 Specials preserved across subsequent auto-scans
func TestThreeTierMatchingSplitCourAndManualPreservationA07(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	session := domain.Principal{Kind: "session", UserID: "adm_1", Username: "admin", Scope: domain.ScopeReadWrite}

	// Build an Emby Series (TMDB 1429) with:
	// - Season 00 (Specials, 2 actual episodes)
	// - Season 04 (28 actual episodes: EP 1..16 = Part 1, EP 17..28 = Part 2)
	part1Dates := makeWeeklyDates("2020-12-07", 16)
	part2Dates := makeWeeklyDates("2022-01-10", 12)
	season2Dates := makeWeeklyDates("2024-04-05", 12)

	snapshot := []emby.Item{
		{ID: "ser-titan", Name: "Titan Chronicles", Type: "Series", ServerID: "srv-1", ProviderIDs: map[string]string{"tmdb": "1429"}},
		{ID: "sea-titan-0", Name: "Specials", Type: "Season", ServerID: "srv-1", SeriesID: "ser-titan", IndexNumber: intPtr(0)},
		{ID: "ep-titan-s0-1", Name: "OVA 1", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-titan", SeasonID: "sea-titan-0", ParentIndexNumber: intPtr(0), IndexNumber: intPtr(1), PremiereDate: "2023-03-04", LocationType: "FileSystem"},
		{ID: "ep-titan-s0-2", Name: "OVA 2", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-titan", SeasonID: "sea-titan-0", ParentIndexNumber: intPtr(0), IndexNumber: intPtr(2), PremiereDate: "2023-11-05", LocationType: "FileSystem"},
		{ID: "sea-titan-4", Name: "Season 4", Type: "Season", ServerID: "srv-1", SeriesID: "ser-titan", IndexNumber: intPtr(4)},

		// L2 TMDB API movie candidate
		{ID: "mv-tmdb", Name: "Starlight Movie", Type: "Movie", ServerID: "srv-1", PremiereDate: "2025-05-01", ProviderIDs: map[string]string{"tmdb": "55555"}, LocationType: "Remote"},

		// L2 Name-stripping series candidate (no TMDB mapping)
		{ID: "ser-star", Name: "星辰物语", OriginalTitle: "Hoshikuzu Monogatari", Type: "Series", ServerID: "srv-1"},
		{ID: "sea-star-2", Name: "Season 2", Type: "Season", ServerID: "srv-1", SeriesID: "ser-star", IndexNumber: intPtr(2)},
	}

	for i, dt := range part1Dates {
		snapshot = append(snapshot, emby.Item{
			ID: fmt.Sprintf("ep-titan-s4-%d", i+1), Name: fmt.Sprintf("S4E%d", i+1), Type: "Episode",
			ServerID: "srv-1", SeriesID: "ser-titan", SeasonID: "sea-titan-4",
			ParentIndexNumber: intPtr(4), IndexNumber: intPtr(i + 1), PremiereDate: dt, LocationType: "Remote",
		})
	}
	for i, dt := range part2Dates {
		snapshot = append(snapshot, emby.Item{
			ID: fmt.Sprintf("ep-titan-s4-%d", 17+i), Name: fmt.Sprintf("S4E%d", 17+i), Type: "Episode",
			ServerID: "srv-1", SeriesID: "ser-titan", SeasonID: "sea-titan-4",
			ParentIndexNumber: intPtr(4), IndexNumber: intPtr(17 + i), PremiereDate: dt, LocationType: "Remote",
		})
	}
	for i, dt := range season2Dates {
		snapshot = append(snapshot, emby.Item{
			ID: fmt.Sprintf("ep-star-s2-%d", i+1), Name: fmt.Sprintf("S2E%d", i+1), Type: "Episode",
			ServerID: "srv-1", SeriesID: "ser-star", SeasonID: "sea-star-2",
			ParentIndexNumber: intPtr(2), IndexNumber: intPtr(i + 1), PremiereDate: dt, LocationType: "FileSystem",
		})
	}

	fakeEmby := &fakeEmbyClient{
		serverInfo: emby.ServerInfo{ID: "srv-1", ServerName: "Emby"},
		libraries:  []emby.LibraryFolder{{ID: "lib-1", Name: "Anime"}},
		snapshot:   snapshot,
	}
	fakeTMDB := &fakeTMDBClient{
		results: map[string][]tmdb.SearchResult{
			"星光剧场版": {
				{MediaType: "movie", ID: 55555, Title: "星光剧场版", OriginalTitle: "Starlight Movie", Date: "2025-05-01"},
			},
		},
	}

	st, _, _, _, embySvc, _ := setupEmbyTestEnv(t, fakeEmby, fakeTMDB, map[int64]mapping.Target{
		2001: {Kind: "tv", ID: "1429"},
		2002: {Kind: "tv", ID: "1429"},
		2003: {Kind: "tv", ID: "1429"},
	})

	// Part 1 uses continuous Bangumi numbering starting at 60 (60..75).
	wPart1, _ := seedWorkWithEpisodes(t, st, 2001, "Titan Final Part 1", "巨人 最终季 Part 1", part1Dates[0], domain.StatusWatching, 60, part1Dates)

	// Part 2 has an early screening shift (-5 days on ep 1) and a missing air_date on ep 3.
	part2Noisy := append([]string(nil), part2Dates...)
	part2Noisy[0] = "2022-01-05" // 5 days early (within ±14 days!)
	part2Noisy[2] = ""           // missing air_date
	wPart2, _ := seedWorkWithEpisodes(t, st, 2002, "Titan Final Part 2", "巨人 最终季 Part 2", part2Dates[0], domain.StatusWatching, 76, part2Noisy)

	// Special OVA (will be manually bound to Season 00).
	wSpecial, _ := seedWorkWithEpisodes(t, st, 2003, "Titan Final Specials", "巨人 完结篇", "2023-03-04", domain.StatusWish, 1, []string{"2023-03-04", "2023-11-05"})

	// L2 TMDB API work.
	wTMDB, _ := seedWorkWithEpisodes(t, st, 3001, "Starlight Movie", "星光剧场版", "2025-05-01", domain.StatusWish, 1, []string{"2025-05-01"})

	// L2 Name-stripping work ("第二季" stripped to match Emby "星辰物语").
	wNameStrip, _ := seedWorkWithEpisodes(t, st, 4001, "Hoshikuzu Monogatari Season 2", "星辰物语 第二季", season2Dates[0], domain.StatusWatching, 1, season2Dates)

	if _, err := embySvc.ConfigureTMDB(ctx, session, "tmdb-test-key"); err != nil {
		t.Fatalf("ConfigureTMDB: %v", err)
	}
	if _, err := embySvc.ConfigureEmby(ctx, session, core.ConfigureEmbyInput{
		BaseURL: "http://emby:8096", APIKey: "emby-key", LibraryIDs: []string{"lib-1"},
	}); err != nil {
		t.Fatalf("ConfigureEmby: %v", err)
	}

	summary, err := embySvc.SyncLibrarySnapshot(ctx)
	if err != nil {
		t.Fatalf("SyncLibrarySnapshot: %v", err)
	}
	if summary.WorksInLibrary != 4 || summary.WorksMissing != 1 {
		t.Fatalf("expected 4 in_library + 1 missing (Season 00 special excluded from auto), got %+v", summary)
	}

	// Verify Part 1 bound to sea-titan-4 [1..16] and Part 2 bound to sea-titan-4 [17..28].
	b1, err := embySvc.ListWorkBindings(ctx, wPart1.ID)
	if err != nil || len(b1) != 1 || b1[0].EmbyItemID != "sea-titan-4" || *b1[0].EpisodeStart != 1 || *b1[0].EpisodeEnd != 16 {
		t.Fatalf("Part 1 binding mismatch: %+v (err=%v)", b1, err)
	}
	b2, err := embySvc.ListWorkBindings(ctx, wPart2.ID)
	if err != nil || len(b2) != 1 || b2[0].EmbyItemID != "sea-titan-4" || *b2[0].EpisodeStart != 17 || *b2[0].EpisodeEnd != 28 {
		t.Fatalf("Part 2 binding mismatch: %+v (err=%v)", b2, err)
	}

	// Verify L2 TMDB API match and L2 Name-stripping match.
	bTMDB, _ := embySvc.ListWorkBindings(ctx, wTMDB.ID)
	if len(bTMDB) != 1 || bTMDB[0].EmbyItemID != "mv-tmdb" || bTMDB[0].Kind != domain.MediaBindingMovie {
		t.Fatalf("L2 TMDB API binding mismatch: %+v", bTMDB)
	}
	bName, _ := embySvc.ListWorkBindings(ctx, wNameStrip.ID)
	if len(bName) != 1 || bName[0].EmbyItemID != "sea-star-2" || *bName[0].EpisodeStart != 1 || *bName[0].EpisodeEnd != 12 {
		t.Fatalf("L2 name-stripping binding mismatch: %+v", bName)
	}

	// L3 visual picker: list seasons (must include Season 00) and preview episodes, then bind manually.
	seasons, err := embySvc.ListSeriesSeasons(ctx, "ser-titan")
	if err != nil || len(seasons) != 2 || *seasons[0].SeasonNumber != 0 || seasons[0].ActualEpisodeCount != 2 {
		t.Fatalf("ListSeriesSeasons mismatch: %+v (err=%v)", seasons, err)
	}
	s0Eps, err := embySvc.ListSeasonEpisodes(ctx, "sea-titan-0")
	if err != nil || len(s0Eps) != 2 {
		t.Fatalf("ListSeasonEpisodes(Season 00) mismatch: %+v (err=%v)", s0Eps, err)
	}

	manualBindings, newStatus, err := embySvc.SetManualMediaBindings(ctx, session, wSpecial.ID, []core.ManualMediaBindingInput{
		{EmbyItemID: "sea-titan-0", Kind: domain.MediaBindingSeason, EpisodeStart: int64Ptr(1), EpisodeEnd: int64Ptr(2)},
	})
	if err != nil || newStatus != domain.MediaInLibrary || len(manualBindings) != 1 || manualBindings[0].Source != domain.MediaBindingManual {
		t.Fatalf("SetManualMediaBindings mismatch: status=%s bindings=%+v err=%v", newStatus, manualBindings, err)
	}

	// Re-run automatic scan: manual binding MUST be preserved!
	summary2, err := embySvc.SyncLibrarySnapshot(ctx)
	if err != nil || summary2.ManualPreserved != 1 || summary2.WorksInLibrary != 5 {
		t.Fatalf("expected manual binding preserved on re-sync, got %+v (err=%v)", summary2, err)
	}
	afterManual, _ := embySvc.ListWorkBindings(ctx, wSpecial.ID)
	if len(afterManual) != 1 || afterManual[0].Source != domain.MediaBindingManual || afterManual[0].EmbyItemID != "sea-titan-0" {
		t.Fatalf("manual binding was overwritten: %+v", afterManual)
	}
}

// TestEmbyOneWayWatchSyncAndWebhookA08 verifies A08 (D9 & D10):
//   - First enable builds baseline without spamming footprints or Bangumi writes
//   - Test playback (Played == false) is completely ignored
//   - Skipping ED (Played == true) auto-derives episode from bound season/range, writes emby footprint,
//     enqueues Bangumi episode write, and promotes wish/on_hold -> watching
//   - Watching final main episode keeps work in watching (no auto-complete), exposing AllMainEpisodesWatched=true
//   - Webhook wakeup supports both URL token and Header secret and rejects bad tokens
func TestEmbyOneWayWatchSyncAndWebhookA08(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	session := domain.Principal{Kind: "session", UserID: "adm_1", Username: "admin", Scope: domain.ScopeReadWrite}

	dates := makeWeeklyDates("2026-01-05", 3)
	snapshot := []emby.Item{
		{ID: "ser-a", Name: "Alpha", Type: "Series", ServerID: "srv-1", ProviderIDs: map[string]string{"tmdb": "7001"}},
		{ID: "sea-a-1", Name: "Season 1", Type: "Season", ServerID: "srv-1", SeriesID: "ser-a", IndexNumber: intPtr(1)},
		// Emby Season 1 has episodes 11, 12, 13 (representing Part 2 range 11..13).
		{ID: "ep-11", Name: "Ep 11", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-a", SeasonID: "sea-a-1", ParentIndexNumber: intPtr(1), IndexNumber: intPtr(11), PremiereDate: dates[0], LocationType: "Remote"},
		{ID: "ep-12", Name: "Ep 12", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-a", SeasonID: "sea-a-1", ParentIndexNumber: intPtr(1), IndexNumber: intPtr(12), PremiereDate: dates[1], LocationType: "Remote"},
		{ID: "ep-13", Name: "Ep 13", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-a", SeasonID: "sea-a-1", ParentIndexNumber: intPtr(1), IndexNumber: intPtr(13), PremiereDate: dates[2], LocationType: "Remote"},
	}

	// Initially ep-11 was already watched before enabling watch sync.
	fakeEmby := &fakeEmbyClient{
		serverInfo: emby.ServerInfo{ID: "srv-1", ServerName: "Emby"},
		libraries:  []emby.LibraryFolder{{ID: "lib-1", Name: "Anime"}},
		users:      []emby.User{{ID: "u-ogas", Name: "Ogas"}},
		snapshot:   snapshot,
		playedItems: []emby.Item{
			{
				ID: "ep-11", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-a", SeasonID: "sea-a-1",
				ParentIndexNumber: intPtr(1), IndexNumber: intPtr(11), LocationType: "Remote",
				UserData: &emby.UserData{Played: true, LastPlayedDate: "2026-01-10T10:00:00Z"},
			},
		},
	}

	st, queue, libSvc, fpSvc, embySvc, bgmRec := setupEmbyTestEnv(t, fakeEmby, &fakeTMDBClient{}, map[int64]mapping.Target{
		5001: {Kind: "tv", ID: "7001"},
	})

	// Work starts in "wish" status with 3 main episodes (Bangumi sort 1, 2, 3).
	work, eps := seedWorkWithEpisodes(t, st, 5001, "Alpha Part 2", "阿尔法 第二部分", dates[0], domain.StatusWish, 1, dates)

	cfgStatus, err := embySvc.ConfigureEmby(ctx, session, core.ConfigureEmbyInput{
		BaseURL:          "http://emby:8096",
		APIKey:           "emby-key",
		LibraryIDs:       []string{"lib-1"},
		WatchSyncEnabled: boolPtr(true),
		WatchUserID:      strPtr("u-ogas"),
	})
	if err != nil {
		t.Fatalf("ConfigureEmby: %v", err)
	}
	webhookSecret := cfgStatus.WebhookSecret

	// Sync snapshot so auto-binding (sea-a-1, 11..13) is established.
	if _, err := embySvc.SyncLibrarySnapshot(ctx); err != nil {
		t.Fatalf("SyncLibrarySnapshot: %v", err)
	}

	// Step 1: First poll establishes baseline for ep-11 -> ZERO footprints, ZERO Bangumi writes, status stays wish.
	baseSummary, err := embySvc.PollWatchProgress(ctx)
	if err != nil {
		t.Fatalf("PollWatchProgress (baseline): %v", err)
	}
	if !baseSummary.BaselineEstablished || baseSummary.EpisodesMarked != 0 || baseSummary.WorksPromoted != 0 {
		t.Fatalf("unexpected baseline summary: %+v", baseSummary)
	}
	tl, _ := fpSvc.ListTimeline(ctx, core.FootprintFilter{WorkID: work.ID})
	if len(tl.Groups) != 0 {
		t.Fatalf("baseline must not create footprints, got %+v", tl.Groups)
	}

	// Step 2: Test playback (Played=false) on ep-12 -> ignored by both webhook and poll!
	whIgnored, err := embySvc.HandleWebhook(ctx, core.EmbyWebhookInput{
		Token:              webhookSecret,
		Event:              "playback.stop",
		ServerID:           "srv-1",
		UserID:             "u-ogas",
		ItemID:             "ep-12",
		PlayedToCompletion: boolPtr(false),
		Played:             boolPtr(false),
	})
	if err != nil || !whIgnored.Ignored || whIgnored.Enqueued {
		t.Fatalf("test playback webhook should be ignored, got %+v err=%v", whIgnored, err)
	}

	fakeEmby.mu.Lock()
	fakeEmby.playedItems = append(fakeEmby.playedItems, emby.Item{
		ID: "ep-12", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-a", SeasonID: "sea-a-1",
		ParentIndexNumber: intPtr(1), IndexNumber: intPtr(12), LocationType: "Remote",
		UserData: &emby.UserData{Played: false, PlaybackPositionTicks: 600_000_000},
	})
	fakeEmby.mu.Unlock()

	testPlaySummary, err := embySvc.PollWatchProgress(ctx)
	if err != nil || testPlaySummary.EpisodesMarked != 0 || testPlaySummary.WorksPromoted != 0 {
		t.Fatalf("Played=false test playback must be ignored, got %+v err=%v", testPlaySummary, err)
	}

	// Step 3: Skip ED on ep-12 -> Emby marks Played=true, webhook wakes poll, Bangumi EP 2 synced & wish -> watching!
	if _, err := embySvc.HandleWebhook(ctx, core.EmbyWebhookInput{Token: "wrong-secret"}); !errors.Is(err, domain.ErrUnauthorized) {
		t.Fatalf("expected ErrUnauthorized for bad webhook secret, got %v", err)
	}

	fakeEmby.mu.Lock()
	fakeEmby.playedItems[1].UserData.Played = true
	fakeEmby.playedItems[1].UserData.LastPlayedDate = "2026-06-15T14:30:00Z"
	fakeEmby.mu.Unlock()

	whOK, err := embySvc.HandleWebhook(ctx, core.EmbyWebhookInput{
		Token:              webhookSecret,
		Event:              "playback.stop",
		ServerID:           "srv-1",
		UserID:             "u-ogas",
		ItemID:             "ep-12",
		PlayedToCompletion: boolPtr(true),
	})
	if err != nil || !whOK.Accepted || !whOK.Enqueued {
		t.Fatalf("expected webhook wakeup to enqueue poll, got %+v err=%v", whOK, err)
	}

	// Drain worker queue (runs emby_watch_poll + resulting bangumi_write jobs).
	for {
		ok, err := queue.ProcessOne(ctx)
		if err != nil {
			t.Fatalf("queue.ProcessOne: %v", err)
		}
		if !ok {
			break
		}
	}

	detail, err := libSvc.GetWorkDetail(ctx, work.ID, false)
	if err != nil {
		t.Fatalf("GetWorkDetail: %v", err)
	}
	if detail.Work.Status == nil || *detail.Work.Status != domain.StatusWatching {
		t.Fatalf("expected work promoted wish -> watching, got %v", detail.Work.Status)
	}
	if detail.Episodes[1].Status != domain.EpisodeCompleted {
		t.Fatalf("expected Bangumi EP 2 marked completed, got %s", detail.Episodes[1].Status)
	}
	if detail.Episodes[0].Status != domain.EpisodeUncollected {
		t.Fatalf("baseline EP 1 should remain uncollected locally, got %s", detail.Episodes[0].Status)
	}
	tl2, _ := fpSvc.ListTimeline(ctx, core.FootprintFilter{WorkID: work.ID})
	if len(tl2.Groups) != 1 || tl2.Groups[0].EpisodeCount != 1 || tl2.Groups[0].Items[0].Source != domain.FootprintSourceEmby {
		t.Fatalf("expected 1 emby footprint for EP 2, got %+v", tl2.Groups)
	}

	bgmRec.mu.Lock()
	epCalls := len(bgmRec.episodeCalls)
	colCalls := len(bgmRec.collectionCalls)
	firstEpID := int64(0)
	if epCalls > 0 {
		firstEpID = bgmRec.episodeCalls[0].episodeID
	}
	bgmRec.mu.Unlock()
	if epCalls != 1 || firstEpID != eps[1].BangumiEpisodeID {
		t.Fatalf("expected 1 Bangumi episode write for ep 2 (%d), got %d calls (first=%d)", eps[1].BangumiEpisodeID, epCalls, firstEpID)
	}
	if colCalls != 1 {
		t.Fatalf("expected 1 Bangumi collection promotion write (watching), got %d", colCalls)
	}

	// Step 4: Mark EP 1 watched locally, then finish final EP 3 (Emby ep-13) -> stays watching (NEVER auto-completes!).
	if _, err := libSvc.SetEpisodeStatus(ctx, session, work.ID, eps[0].ID, domain.EpisodeCompleted); err != nil {
		t.Fatalf("SetEpisodeStatus ep 1: %v", err)
	}
	fakeEmby.mu.Lock()
	fakeEmby.playedItems = append(fakeEmby.playedItems, emby.Item{
		ID: "ep-13", Type: "Episode", ServerID: "srv-1", SeriesID: "ser-a", SeasonID: "sea-a-1",
		ParentIndexNumber: intPtr(1), IndexNumber: intPtr(13), LocationType: "Remote",
		UserData: &emby.UserData{Played: true, LastPlayedDate: "2026-06-15T15:00:00Z"},
	})
	fakeEmby.mu.Unlock()

	finalSummary, err := embySvc.PollWatchProgress(ctx)
	if err != nil || finalSummary.EpisodesMarked != 1 || finalSummary.WorksPromoted != 0 {
		t.Fatalf("unexpected final ep summary: %+v err=%v", finalSummary, err)
	}

	finalDetail, err := libSvc.GetWorkDetail(ctx, work.ID, false)
	if err != nil {
		t.Fatalf("GetWorkDetail final: %v", err)
	}
	if !finalDetail.AllMainEpisodesWatched {
		t.Fatalf("expected AllMainEpisodesWatched=true after final episode")
	}
	if finalDetail.Work.Status == nil || *finalDetail.Work.Status != domain.StatusWatching {
		t.Fatalf("final episode MUST keep work in watching (not auto-completed), got %v", finalDetail.Work.Status)
	}
	tlFinal, _ := fpSvc.ListTimeline(ctx, core.FootprintFilter{WorkID: work.ID})
	if len(tlFinal.Groups) != 1 || tlFinal.Groups[0].WorkCompleted {
		t.Fatalf("final episode watch sync must NOT record work_completed footprint: %+v", tlFinal.Groups)
	}
}
