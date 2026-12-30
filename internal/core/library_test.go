package core_test

import (
	"context"
	"errors"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/bangumi"
	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/worker"
)

type fakeBangumiClient struct {
	mu              sync.Mutex
	me              bangumi.User
	collections     []bangumi.CollectionEntry
	episodesBySubj  map[int64][]bangumi.EpisodeEntry
	searchResults   []bangumi.Subject
	searchCalls     int
	collectionCalls []struct {
		SubjectID int64
		Status    domain.CollectionStatus
	}
	episodeCalls []struct {
		EpisodeID int64
		Status    domain.EpisodeStatus
	}
	batchCalls []struct {
		SubjectID  int64
		EpisodeIDs []int64
		Status     domain.EpisodeStatus
	}
	nextWriteErr error
}

func (f *fakeBangumiClient) GetMe(_ context.Context) (bangumi.User, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.me.ID == 0 {
		return bangumi.User{}, &bangumi.APIError{StatusCode: 401, Message: "unauthorized"}
	}
	return f.me, nil
}

func (f *fakeBangumiClient) ListAllAnimeCollections(_ context.Context, _ string) ([]bangumi.CollectionEntry, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]bangumi.CollectionEntry(nil), f.collections...), nil
}

func (f *fakeBangumiClient) GetSubject(_ context.Context, subjectID int64) (bangumi.Subject, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	for _, c := range f.collections {
		if c.SubjectID == subjectID {
			return c.Subject, nil
		}
	}
	return bangumi.Subject{}, &bangumi.APIError{StatusCode: 404, Message: "not found"}
}

func (f *fakeBangumiClient) ListUserSubjectEpisodes(_ context.Context, subjectID int64) ([]bangumi.EpisodeEntry, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]bangumi.EpisodeEntry(nil), f.episodesBySubj[subjectID]...), nil
}

func (f *fakeBangumiClient) ListSubjectEpisodes(_ context.Context, subjectID int64) ([]bangumi.EpisodeEntry, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]bangumi.EpisodeEntry(nil), f.episodesBySubj[subjectID]...), nil
}

func (f *fakeBangumiClient) SearchAnime(_ context.Context, _ string, limit, offset int) (bangumi.SearchPage, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.searchCalls++
	return bangumi.SearchPage{
		Total:  int64(len(f.searchResults)),
		Limit:  limit,
		Offset: offset,
		Data:   append([]bangumi.Subject(nil), f.searchResults...),
	}, nil
}

func (f *fakeBangumiClient) UpsertCollection(_ context.Context, subjectID int64, status domain.CollectionStatus) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.nextWriteErr != nil {
		err := f.nextWriteErr
		f.nextWriteErr = nil
		return err
	}
	f.collectionCalls = append(f.collectionCalls, struct {
		SubjectID int64
		Status    domain.CollectionStatus
	}{SubjectID: subjectID, Status: status})
	return nil
}

func (f *fakeBangumiClient) UpdateEpisode(_ context.Context, episodeID int64, status domain.EpisodeStatus) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.nextWriteErr != nil {
		err := f.nextWriteErr
		f.nextWriteErr = nil
		return err
	}
	f.episodeCalls = append(f.episodeCalls, struct {
		EpisodeID int64
		Status    domain.EpisodeStatus
	}{EpisodeID: episodeID, Status: status})
	return nil
}

func (f *fakeBangumiClient) BatchUpdateEpisodes(_ context.Context, subjectID int64, episodeIDs []int64, status domain.EpisodeStatus) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.nextWriteErr != nil {
		err := f.nextWriteErr
		f.nextWriteErr = nil
		return err
	}
	f.batchCalls = append(f.batchCalls, struct {
		SubjectID  int64
		EpisodeIDs []int64
		Status     domain.EpisodeStatus
	}{SubjectID: subjectID, EpisodeIDs: append([]int64(nil), episodeIDs...), Status: status})
	return nil
}

func adminPrincipal() domain.Principal {
	return domain.Principal{
		Kind:     "session",
		UserID:   "adm_test",
		Username: "admin",
		Scope:    domain.ScopeReadWrite,
	}
}

func newTestLibraryStack(t *testing.T, dbPath string, fake *fakeBangumiClient, nowFn func() time.Time) (*store.Store, *worker.Queue, *core.LibraryService, *core.FootprintService) {
	t.Helper()
	st, err := store.Open(context.Background(), dbPath)
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("library-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox() error = %v", err)
	}
	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{Now: nowFn})
	fpSvc := core.NewFootprintService(st, nowFn)
	libSvc := core.NewLibraryService(st, box, settingsSvc, queue, fpSvc, core.LibraryOptions{
		ClientFactory: func(_ string, _ domain.OutboundProxyConfig) (core.BangumiClient, error) {
			return fake, nil
		},
		Now: nowFn,
	})
	return st, queue, libSvc, fpSvc
}

func TestA02OptimisticWritesCoalescing429AndRestartRecovery(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	dbPath := filepath.Join(t.TempDir(), "a02.db")

	clock := time.Date(2026, 6, 15, 10, 0, 0, 0, time.UTC)
	nowFn := func() time.Time { return clock }

	fake := &fakeBangumiClient{
		me: bangumi.User{ID: 1001, Username: "ogas", Nickname: "Ogas"},
		collections: []bangumi.CollectionEntry{
			{
				SubjectID: 400602,
				Status:    domain.StatusWish,
				Subject: bangumi.Subject{
					ID: 400602, Type: 2, Name: "葬送のフリーレン", NameCN: "葬送的芙莉莲", TotalEpisodes: 12,
				},
			},
		},
	}

	st, queue, libSvc, _ := newTestLibraryStack(t, dbPath, fake, nowFn)

	// 1. Configure Bangumi: token is encrypted at rest and triggers initial sync.
	cfgStatus, err := libSvc.ConfigureBangumi(ctx, adminPrincipal(), "bgm-plain-secret-token")
	if err != nil {
		t.Fatalf("ConfigureBangumi() error = %v", err)
	}
	if !cfgStatus.Connected || cfgStatus.Username != "ogas" {
		t.Fatalf("unexpected status: %+v", cfgStatus)
	}
	rawSetting, err := st.Reader().GetSetting(ctx, "bangumi_config")
	if err != nil {
		t.Fatalf("GetSetting(bangumi_config) error = %v", err)
	}
	if strings.Contains(rawSetting.ValueJson, "bgm-plain-secret-token") {
		t.Fatalf("plaintext bangumi token leaked into SQLite: %s", rawSetting.ValueJson)
	}

	// Process initial sync job.
	if processed, err := queue.ProcessOne(ctx); err != nil || !processed {
		t.Fatalf("ProcessOne(sync) = (%v, %v), want (true, nil)", processed, err)
	}

	page, err := libSvc.ListWorks(ctx, core.ListWorksFilter{})
	if err != nil || len(page.Items) != 1 {
		t.Fatalf("ListWorks() = (%d items, %v), want 1 item", len(page.Items), err)
	}
	workID := page.Items[0].ID

	// 2. Rapid optimistic clicks: wish -> watching -> completed.
	// Local DB updates immediately; worker queue coalesces into ONE bangumi_write job!
	start := time.Now()
	if _, err := libSvc.SetWorkStatus(ctx, adminPrincipal(), workID, domain.StatusWatching); err != nil {
		t.Fatalf("SetWorkStatus(watching) error = %v", err)
	}
	updated, err := libSvc.SetWorkStatus(ctx, adminPrincipal(), workID, domain.StatusCompleted)
	if err != nil {
		t.Fatalf("SetWorkStatus(completed) error = %v", err)
	}
	if elapsed := time.Since(start); elapsed > 200*time.Millisecond {
		t.Fatalf("optimistic writes took %s, expected fast local commit", elapsed)
	}
	if updated.Status == nil || *updated.Status != domain.StatusCompleted {
		t.Fatalf("expected immediate status=completed, got %+v", updated.Status)
	}

	// 3. Simulate 429 Retry-After=30s on first worker attempt.
	fake.nextWriteErr = &bangumi.APIError{StatusCode: 429, Message: "rate limited", RetryAfter: 30 * time.Second}
	if processed, err := queue.ProcessOne(ctx); err != nil || !processed {
		t.Fatalf("ProcessOne(429) = (%v, %v)", processed, err)
	}
	// Before 30s passes, job is cooling down and not ready yet.
	clock = clock.Add(10 * time.Second)
	if processed, err := queue.ProcessOne(ctx); err != nil || processed {
		t.Fatalf("expected no ready job during Retry-After cooldown, got (%v, %v)", processed, err)
	}

	// 4. Simulate container restart: close store, reopen from same dbPath, advance past Retry-After.
	if err := st.Close(); err != nil {
		t.Fatalf("st.Close() error = %v", err)
	}
	clock = clock.Add(25 * time.Second)
	_, queue2, _, _ := newTestLibraryStack(t, dbPath, fake, nowFn)

	if processed, err := queue2.ProcessOne(ctx); err != nil || !processed {
		t.Fatalf("ProcessOne(after restart) = (%v, %v), want (true, nil)", processed, err)
	}

	// Only ONE upstream UpsertCollection call was made, with final intent "completed"!
	if len(fake.collectionCalls) != 1 || fake.collectionCalls[0].Status != domain.StatusCompleted {
		t.Fatalf("expected 1 coalesced UpsertCollection(completed), got %+v", fake.collectionCalls)
	}

	// 5. Reject token belonging to a different Bangumi user_id.
	fakeOtherUser := &fakeBangumiClient{me: bangumi.User{ID: 9999, Username: "other"}}
	_, _, libSvcOther, _ := newTestLibraryStack(t, dbPath, fakeOtherUser, nowFn)
	if _, err := libSvcOther.ConfigureBangumi(ctx, adminPrincipal(), "other-token"); !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("ConfigureBangumi(different user) error = %v, want ErrConflict", err)
	}
}

func TestA03ReadOnlySearchLocalFTS5AndRecommendations(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	dbPath := filepath.Join(t.TempDir(), "a03.db")
	nowFn := func() time.Time { return time.Date(2026, 6, 15, 10, 0, 0, 0, time.UTC) }

	fake := &fakeBangumiClient{
		me: bangumi.User{ID: 1001, Username: "ogas"},
		collections: []bangumi.CollectionEntry{
			{SubjectID: 1, Status: domain.StatusWish, Subject: bangumi.Subject{ID: 1, Type: 2, Name: "Sousou no Frieren", NameCN: "葬送的芙莉莲"}},
			{SubjectID: 2, Status: domain.StatusWish, Subject: bangumi.Subject{ID: 2, Type: 2, Name: "Bocchi the Rock!", NameCN: "孤独摇滚！"}},
			{SubjectID: 3, Status: domain.StatusWish, Subject: bangumi.Subject{ID: 3, Type: 2, Name: "Dungeon Meshi", NameCN: "迷宫饭"}},
			{SubjectID: 4, Status: domain.StatusWish, Subject: bangumi.Subject{ID: 4, Type: 2, Name: "Dragon Ball", NameCN: "龙珠"}},
		},
		searchResults: []bangumi.Subject{
			{ID: 1, Type: 2, Name: "Sousou no Frieren", NameCN: "葬送的芙莉莲"},
			{ID: 999, Type: 2, Name: "Uncollected Anime", NameCN: "未收藏动画"},
		},
	}

	st, queue, libSvc, _ := newTestLibraryStack(t, dbPath, fake, nowFn)
	if _, err := libSvc.ConfigureBangumi(ctx, adminPrincipal(), "tok"); err != nil {
		t.Fatalf("ConfigureBangumi() error = %v", err)
	}
	if _, err := queue.ProcessOne(ctx); err != nil {
		t.Fatalf("sync ProcessOne() error = %v", err)
	}

	// Mark subject 1 as media_status='missing' to test single-SQL media_status filtering.
	if _, err := st.WriteDB().ExecContext(ctx, `UPDATE works SET media_status = 'missing' WHERE bangumi_subject_id = 1`); err != nil {
		t.Fatalf("update media_status error = %v", err)
	}

	// 1. Local FTS5 trigram search (>= 3 runes).
	ftsPage, err := libSvc.ListWorks(ctx, core.ListWorksFilter{Query: "芙莉莲"})
	if err != nil {
		t.Fatalf("ListWorks(FTS) error = %v", err)
	}
	if ftsPage.Total != 1 || ftsPage.Items[0].BangumiSubjectID != 1 {
		t.Fatalf("FTS search unexpected result: %+v", ftsPage)
	}

	// 2. Short query (< 3 runes) falls back cleanly to LIKE.
	shortPage, err := libSvc.ListWorks(ctx, core.ListWorksFilter{Query: "龙"})
	if err != nil {
		t.Fatalf("ListWorks(short) error = %v", err)
	}
	if shortPage.Total != 1 || shortPage.Items[0].BangumiSubjectID != 4 {
		t.Fatalf("short search unexpected result: %+v", shortPage)
	}

	// 3. media_status filter.
	missing := domain.MediaMissing
	missingPage, err := libSvc.ListWorks(ctx, core.ListWorksFilter{MediaStatus: &missing})
	if err != nil {
		t.Fatalf("ListWorks(missing) error = %v", err)
	}
	if missingPage.Total != 1 || missingPage.Items[0].BangumiSubjectID != 1 {
		t.Fatalf("media_status=missing unexpected result: %+v", missingPage)
	}

	// 4. Random wish recommendations (max 3).
	recs, err := libSvc.RecommendWishWorks(ctx, 3)
	if err != nil {
		t.Fatalf("RecommendWishWorks() error = %v", err)
	}
	if len(recs) != 3 {
		t.Fatalf("expected 3 random wish recommendations, got %d", len(recs))
	}

	// 5. Read-only Bangumi search: strictly 1 upstream POST, 20/page, annotates local status, does not insert subject 999.
	searchRes, err := libSvc.SearchBangumi(ctx, "芙莉莲", 1)
	if err != nil {
		t.Fatalf("SearchBangumi() error = %v", err)
	}
	if fake.searchCalls != 1 {
		t.Fatalf("expected 1 upstream search POST, got %d", fake.searchCalls)
	}
	if searchRes.PageSize != 20 || len(searchRes.Items) != 2 {
		t.Fatalf("unexpected search response: %+v", searchRes)
	}
	if searchRes.Items[0].LocalStatus == nil || *searchRes.Items[0].LocalStatus != domain.StatusWish {
		t.Fatalf("expected subject 1 annotated with local status=wish, got %+v", searchRes.Items[0])
	}
	if searchRes.Items[1].LocalWorkID != nil {
		t.Fatalf("expected subject 999 to remain uncollected, got %+v", searchRes.Items[1])
	}
	// Confirm subject 999 was NOT written to SQLite.
	if _, err := st.Reader().GetWorkByBangumiSubjectID(ctx, 999); err == nil {
		t.Fatal("read-only Bangumi search unexpectedly wrote subject 999 into works table")
	}
}

func TestA04FootprintsFoldingAndNoHistoricalImport(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	dbPath := filepath.Join(t.TempDir(), "a04.db")
	clock := time.Date(2026, 8, 20, 15, 0, 0, 0, time.UTC)
	nowFn := func() time.Time { return clock }

	episodes := make([]bangumi.EpisodeEntry, 0, 12)
	for i := 1; i <= 12; i++ {
		episodes = append(episodes, bangumi.EpisodeEntry{
			ID:        int64(1000 + i),
			SubjectID: 200,
			EpType:    0,
			Sort:      float64(i),
			Name:      "Episode",
			Status:    domain.EpisodeUncollected,
		})
	}

	fake := &fakeBangumiClient{
		me: bangumi.User{ID: 1001, Username: "ogas"},
		collections: []bangumi.CollectionEntry{
			{SubjectID: 100, Status: domain.StatusCompleted, Subject: bangumi.Subject{ID: 100, Type: 2, Name: "Old Completed Anime", NameCN: "历史旧看过"}},
			{SubjectID: 200, Status: domain.StatusWatching, Subject: bangumi.Subject{ID: 200, Type: 2, Name: "Current Anime", NameCN: "当前在看", TotalEpisodes: 12}},
		},
		episodesBySubj: map[int64][]bangumi.EpisodeEntry{
			200: episodes,
		},
	}

	_, queue, libSvc, fpSvc := newTestLibraryStack(t, dbPath, fake, nowFn)
	if _, err := libSvc.ConfigureBangumi(ctx, adminPrincipal(), "tok"); err != nil {
		t.Fatalf("ConfigureBangumi() error = %v", err)
	}
	if _, err := queue.ProcessOne(ctx); err != nil {
		t.Fatalf("initial sync ProcessOne() error = %v", err)
	}

	// 1. A04: Initial full Bangumi sync MUST NOT import historical "completed" works into footprints!
	initialTimeline, err := fpSvc.ListTimeline(ctx, core.FootprintFilter{Year: 2026})
	if err != nil {
		t.Fatalf("ListTimeline(initial) error = %v", err)
	}
	if len(initialTimeline.Groups) != 0 {
		t.Fatalf("expected 0 footprints after initial Bangumi sync, got %d", len(initialTimeline.Groups))
	}

	// Find work 200 and lazily load its 12 episodes.
	watching := domain.StatusWatching
	watchingPage, err := libSvc.ListWorks(ctx, core.ListWorksFilter{Status: &watching})
	if err != nil || len(watchingPage.Items) != 1 {
		t.Fatalf("expected 1 watching work, got %+v (%v)", watchingPage, err)
	}
	workID := watchingPage.Items[0].ID

	detail, err := libSvc.GetWorkDetail(ctx, workID, false)
	if err != nil || len(detail.Episodes) != 12 {
		t.Fatalf("GetWorkDetail() = (%d eps, %v), want 12", len(detail.Episodes), err)
	}

	// 2. Same day: mark EP 1-12 watched and mark work completed.
	if _, err := libSvc.MarkEpisodesUpTo(ctx, adminPrincipal(), workID, 12); err != nil {
		t.Fatalf("MarkEpisodesUpTo(12) error = %v", err)
	}
	if _, err := libSvc.SetWorkStatus(ctx, adminPrincipal(), workID, domain.StatusCompleted); err != nil {
		t.Fatalf("SetWorkStatus(completed) error = %v", err)
	}

	// Worker executes both jobs (batch episodes + collection completed).
	for i := 0; i < 2; i++ {
		if processed, err := queue.ProcessOne(ctx); err != nil || !processed {
			t.Fatalf("ProcessOne(%d) = (%v, %v)", i, processed, err)
		}
	}
	if len(fake.batchCalls) != 1 || len(fake.batchCalls[0].EpisodeIDs) != 12 {
		t.Fatalf("expected 1 batch episode call with 12 IDs, got %+v", fake.batchCalls)
	}

	// 3. Verify /history folds all 13 events into ONE group: "EP 1–12 · 已看完".
	timeline, err := fpSvc.ListTimeline(ctx, core.FootprintFilter{Year: 2026, Month: 8})
	if err != nil {
		t.Fatalf("ListTimeline(2026-08) error = %v", err)
	}
	if len(timeline.Groups) != 1 {
		t.Fatalf("expected 1 folded group, got %d", len(timeline.Groups))
	}
	g := timeline.Groups[0]
	if g.EpisodeLabel != "EP 1–12" || !g.WorkCompleted || g.Summary != "EP 1–12 · 已看完" {
		t.Fatalf("unexpected folded group: label=%q completed=%v summary=%q", g.EpisodeLabel, g.WorkCompleted, g.Summary)
	}
	if timeline.Summary == nil || timeline.Summary.WorksCompleted != 1 || timeline.Summary.EpisodesWatched != 12 {
		t.Fatalf("unexpected annual summary: %+v", timeline.Summary)
	}

	// 4. Edit date, delete, and manually record completion.
	firstFP := g.Items[0]
	edited, err := fpSvc.UpdateDate(ctx, adminPrincipal(), firstFP.ID, "2026-08-19")
	if err != nil || edited.OccurredDate != "2026-08-19" {
		t.Fatalf("UpdateDate() = (%+v, %v)", edited, err)
	}
	if err := fpSvc.Delete(ctx, adminPrincipal(), firstFP.ID); err != nil {
		t.Fatalf("Delete() error = %v", err)
	}

	manual, err := fpSvc.CreateManualCompletion(ctx, adminPrincipal(), workID, "2025-12-31")
	if err != nil || manual.Source != domain.FootprintSourceManual || manual.OccurredDate != "2025-12-31" {
		t.Fatalf("CreateManualCompletion() = (%+v, %v)", manual, err)
	}
	timeline2025, err := fpSvc.ListTimeline(ctx, core.FootprintFilter{Year: 2025})
	if err != nil || len(timeline2025.Groups) != 1 || timeline2025.Groups[0].Summary != "已看完" {
		t.Fatalf("unexpected 2025 timeline: %+v (%v)", timeline2025, err)
	}
}

func TestConfigureBangumiNormalizesBearerAndSurfacesUpstreamDetail(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	st, err := store.Open(ctx, filepath.Join(t.TempDir(), "token.db"))
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("library-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox() error = %v", err)
	}
	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{})
	fpSvc := core.NewFootprintService(st, nil)

	var seenToken string
	fake := &fakeBangumiClient{
		me: bangumi.User{ID: 42, Username: "ogas", Nickname: "Ogas"},
	}
	libSvc := core.NewLibraryService(st, box, settingsSvc, queue, fpSvc, core.LibraryOptions{
		ClientFactory: func(token string, _ domain.OutboundProxyConfig) (core.BangumiClient, error) {
			seenToken = token
			return fake, nil
		},
	})

	if _, err := libSvc.ConfigureBangumi(ctx, adminPrincipal(), ` "Bearer my-clean-token-123" `); err != nil {
		t.Fatalf("ConfigureBangumi() error = %v", err)
	}
	if seenToken != "my-clean-token-123" {
		t.Fatalf("normalized token = %q, want %q", seenToken, "my-clean-token-123")
	}

	fake.me = bangumi.User{}
	_, err = libSvc.ConfigureBangumi(ctx, adminPrincipal(), "bad-token")
	if !errors.Is(err, domain.ErrInvalidArgument) {
		t.Fatalf("ConfigureBangumi(401) error = %v, want ErrInvalidArgument", err)
	}
	if !strings.Contains(err.Error(), "HTTP 401") || !strings.Contains(err.Error(), "unauthorized") {
		t.Fatalf("ConfigureBangumi(401) error = %q, want HTTP 401 and upstream reason", err.Error())
	}
}
