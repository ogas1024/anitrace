package core

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/ogas1024/anitrace/internal/adapter/bangumi"
	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
	"github.com/ogas1024/anitrace/internal/worker"
)

const (
	settingKeyBangumiConfig = "bangumi_config"

	JobKindBangumiWrite = "bangumi_write"
	JobKindBangumiSync  = "bangumi_sync"

	defaultBangumiSyncInterval = 15 * time.Minute
	defaultPageSize            = 24
	maxPageSize                = 100
)

// BangumiClient abstracts the Bangumi /v0 API adapter for testability.
type BangumiClient interface {
	GetMe(ctx context.Context) (bangumi.User, error)
	ListAllAnimeCollections(ctx context.Context, username string) ([]bangumi.CollectionEntry, error)
	GetSubject(ctx context.Context, subjectID int64) (bangumi.Subject, error)
	ListUserSubjectEpisodes(ctx context.Context, subjectID int64) ([]bangumi.EpisodeEntry, error)
	ListSubjectEpisodes(ctx context.Context, subjectID int64) ([]bangumi.EpisodeEntry, error)
	SearchAnime(ctx context.Context, keyword string, limit, offset int) (bangumi.SearchPage, error)
	UpsertCollection(ctx context.Context, subjectID int64, status domain.CollectionStatus) error
	UpdateEpisode(ctx context.Context, episodeID int64, status domain.EpisodeStatus) error
	BatchUpdateEpisodes(ctx context.Context, subjectID int64, episodeIDs []int64, status domain.EpisodeStatus) error
}

// BangumiClientFactory builds a BangumiClient given a decrypted token and outbound proxy config.
type BangumiClientFactory func(token string, proxy domain.OutboundProxyConfig) (BangumiClient, error)

type storedBangumiConfig struct {
	EncryptedToken    string `json:"encrypted_token"`
	UserID            int64  `json:"user_id"`
	Username          string `json:"username"`
	Nickname          string `json:"nickname"`
	InitialSyncDone   bool   `json:"initial_sync_done"`
	LastSyncAt        string `json:"last_sync_at,omitempty"`
	LastSyncError     string `json:"last_sync_error,omitempty"`
	WritePaused       bool   `json:"write_paused"`
	WritePausedReason string `json:"write_paused_reason,omitempty"`
}

type bangumiWritePayload struct {
	Action           string                  `json:"action"` // "collection" | "episode" | "episodes_batch"
	WorkID           string                  `json:"work_id"`
	BangumiSubjectID int64                   `json:"bangumi_subject_id"`
	CollectionStatus domain.CollectionStatus `json:"collection_status,omitempty"`
	EpisodeID        string                  `json:"episode_id,omitempty"`
	BangumiEpisodeID int64                   `json:"bangumi_episode_id,omitempty"`
	BangumiEpIDs     []int64                 `json:"bangumi_episode_ids,omitempty"`
	EpisodeStatus    domain.EpisodeStatus    `json:"episode_status,omitempty"`
}

// ListWorksFilter controls collection wall queries.
type ListWorksFilter struct {
	Status      *domain.CollectionStatus
	MediaStatus *domain.MediaStatus
	Query       string
	Page        int
	PageSize    int
}

// SetWorkStatusBySubjectInput carries optimistic collection updates by Bangumi subject ID
// (e.g. adding directly from Bangumi search results in 0ms).
type SetWorkStatusBySubjectInput struct {
	BangumiSubjectID int64
	Status           domain.CollectionStatus
	Name             string
	NameCN           string
	ImageURL         string
	Summary          string
	AirDate          string
	TotalEpisodes    int64
	Score            *float64
	Rank             *int64
}

// LibraryOptions tunes LibraryService dependencies and intervals.
type LibraryOptions struct {
	ClientFactory BangumiClientFactory
	SyncInterval  time.Duration
	Logger        *slog.Logger
	Now           func() time.Time
}

// LibraryService orchestrates Bangumi sync, collection wall queries, 0ms optimistic writes,
// and read-only Bangumi search.
type LibraryService struct {
	store         *store.Store
	box           *crypto.Box
	settings      *SettingsService
	queue         *worker.Queue
	footprints    *FootprintService
	clientFactory BangumiClientFactory
	syncInterval  time.Duration
	logger        *slog.Logger
	now           func() time.Time

	idMu       sync.RWMutex
	cachedUser *bangumi.User
}

// NewLibraryService creates a LibraryService and registers its worker queue handlers.
func NewLibraryService(
	st *store.Store,
	box *crypto.Box,
	settings *SettingsService,
	queue *worker.Queue,
	footprints *FootprintService,
	opts LibraryOptions,
) *LibraryService {
	factory := opts.ClientFactory
	if factory == nil {
		factory = func(token string, proxy domain.OutboundProxyConfig) (BangumiClient, error) {
			return bangumi.NewClient(bangumi.Options{
				Token: token,
				Proxy: proxy,
			})
		}
	}
	syncInterval := opts.SyncInterval
	if syncInterval <= 0 {
		syncInterval = defaultBangumiSyncInterval
	}
	logger := opts.Logger
	if logger == nil {
		logger = slog.Default()
	}
	nowFn := opts.Now
	if nowFn == nil {
		nowFn = func() time.Time { return time.Now().UTC() }
	}

	svc := &LibraryService{
		store:         st,
		box:           box,
		settings:      settings,
		queue:         queue,
		footprints:    footprints,
		clientFactory: factory,
		syncInterval:  syncInterval,
		logger:        logger,
		now:           nowFn,
	}

	if queue != nil {
		queue.Register(JobKindBangumiWrite, svc.handleBangumiWriteJob)
		queue.Register(JobKindBangumiSync, svc.handleBangumiSyncJob)
	}
	return svc
}

// GetBangumiStatus returns the non-secret Bangumi connection & sync status.
func (s *LibraryService) GetBangumiStatus(ctx context.Context) (domain.BangumiConfigStatus, error) {
	cfg, err := s.loadStoredBangumiConfig(ctx)
	if err != nil {
		return domain.BangumiConfigStatus{}, err
	}
	st := domain.BangumiConfigStatus{
		Connected:         cfg.EncryptedToken != "" && cfg.UserID > 0,
		UserID:            cfg.UserID,
		Username:          cfg.Username,
		Nickname:          cfg.Nickname,
		InitialSyncDone:   cfg.InitialSyncDone,
		LastSyncError:     cfg.LastSyncError,
		WritePaused:       cfg.WritePaused,
		WritePausedReason: cfg.WritePausedReason,
	}
	if cfg.LastSyncAt != "" {
		if t, err := time.Parse(time.RFC3339Nano, cfg.LastSyncAt); err == nil {
			u := t.UTC()
			st.LastSyncAt = &u
		}
	}
	return st, nil
}

func normalizeBangumiToken(raw string) string {
	token := strings.TrimSpace(raw)
	token = strings.Trim(token, `"'`)
	token = strings.TrimSpace(token)
	if len(token) >= 7 && strings.EqualFold(token[:7], "bearer ") {
		token = strings.TrimSpace(token[7:])
	}
	return token
}

// ConfigureBangumi validates a Bangumi access token via GET /v0/me, encrypts it at rest,
// caches the Bangumi identity, and enqueues an initial collection sync.
// Only admin sessions may configure credentials.
func (s *LibraryService) ConfigureBangumi(ctx context.Context, principal domain.Principal, token string) (domain.BangumiConfigStatus, error) {
	if !principal.IsSession() {
		return domain.BangumiConfigStatus{}, domain.ErrForbidden
	}
	token = normalizeBangumiToken(token)
	if token == "" {
		return domain.BangumiConfigStatus{}, fmt.Errorf("%w: bangumi token is required", domain.ErrInvalidArgument)
	}

	proxyCfg, err := s.settings.GetDecryptedProxyConfig(ctx)
	if err != nil {
		return domain.BangumiConfigStatus{}, err
	}
	client, err := s.clientFactory(token, proxyCfg)
	if err != nil {
		return domain.BangumiConfigStatus{}, err
	}

	me, err := client.GetMe(ctx)
	if err != nil {
		if apiErr, ok := bangumi.IsAPIError(err); ok && apiErr.IsUnauthorized() {
			s.logger.Warn("bangumi token validation rejected",
				"status_code", apiErr.StatusCode,
				"token_len", len(token),
				"reason", apiErr.Message,
			)
			if apiErr.Message != "" {
				return domain.BangumiConfigStatus{}, fmt.Errorf("%w: Bangumi 拒绝连接 (HTTP %d): %s", domain.ErrInvalidArgument, apiErr.StatusCode, apiErr.Message)
			}
			return domain.BangumiConfigStatus{}, fmt.Errorf("%w: invalid bangumi access token (HTTP %d)", domain.ErrInvalidArgument, apiErr.StatusCode)
		}
		return domain.BangumiConfigStatus{}, fmt.Errorf("%w: validate bangumi token: %w", domain.ErrUpstream, err)
	}

	existing, err := s.loadStoredBangumiConfig(ctx)
	if err != nil {
		return domain.BangumiConfigStatus{}, err
	}
	if existing.UserID > 0 && existing.UserID != me.ID {
		return domain.BangumiConfigStatus{}, fmt.Errorf("%w: token belongs to Bangumi user %d (%s), expected %d (%s)",
			domain.ErrConflict, me.ID, me.Username, existing.UserID, existing.Username)
	}

	encToken, err := s.box.EncryptString(token)
	if err != nil {
		return domain.BangumiConfigStatus{}, fmt.Errorf("encrypt bangumi token: %w", err)
	}

	existing.EncryptedToken = encToken
	existing.UserID = me.ID
	existing.Username = me.Username
	existing.Nickname = me.Nickname
	existing.WritePaused = false
	existing.WritePausedReason = ""
	existing.LastSyncError = ""

	if err := s.saveStoredBangumiConfig(ctx, existing); err != nil {
		return domain.BangumiConfigStatus{}, err
	}

	s.setCachedUser(&me)

	if s.queue != nil {
		_, _ = s.queue.Enqueue(ctx, worker.EnqueueParams{
			Kind:      JobKindBangumiSync,
			DedupeKey: "bangumi_sync:full",
			Payload:   map[string]any{"trigger": "configure"},
		})
	}

	return s.GetBangumiStatus(ctx)
}

// DisconnectBangumi removes the stored Bangumi access token while preserving local works and footprints.
func (s *LibraryService) DisconnectBangumi(ctx context.Context, principal domain.Principal) error {
	if !principal.IsSession() {
		return domain.ErrForbidden
	}
	existing, err := s.loadStoredBangumiConfig(ctx)
	if err != nil {
		return err
	}
	existing.EncryptedToken = ""
	existing.WritePaused = false
	existing.WritePausedReason = ""
	if err := s.saveStoredBangumiConfig(ctx, existing); err != nil {
		return err
	}
	s.setCachedUser(nil)
	return nil
}

// TriggerBangumiSync enqueues a deduplicated background Bangumi collection sync job.
func (s *LibraryService) TriggerBangumiSync(ctx context.Context, principal domain.Principal) (domain.JobInfo, error) {
	if !principal.CanWrite() {
		return domain.JobInfo{}, domain.ErrForbidden
	}
	cfg, err := s.loadStoredBangumiConfig(ctx)
	if err != nil {
		return domain.JobInfo{}, err
	}
	if cfg.EncryptedToken == "" {
		return domain.JobInfo{}, domain.ErrBangumiNotConfigured
	}
	if s.queue == nil {
		return domain.JobInfo{}, fmt.Errorf("worker queue not initialized")
	}
	job, err := s.queue.Enqueue(ctx, worker.EnqueueParams{
		Kind:      JobKindBangumiSync,
		DedupeKey: "bangumi_sync:full",
		Payload:   map[string]any{"trigger": "manual"},
	})
	if err != nil {
		return domain.JobInfo{}, err
	}
	return toDomainJobInfo(job), nil
}

// RunPeriodicSync runs a 15-minute scheduler loop that enqueues Bangumi collection sync jobs.
func (s *LibraryService) RunPeriodicSync(ctx context.Context) {
	// Warm identity cache on startup if configured.
	if cfg, err := s.loadStoredBangumiConfig(ctx); err == nil && cfg.EncryptedToken != "" && cfg.UserID > 0 {
		s.setCachedUser(&bangumi.User{
			ID:       cfg.UserID,
			Username: cfg.Username,
			Nickname: cfg.Nickname,
		})
	}

	ticker := time.NewTicker(s.syncInterval)
	defer ticker.Stop()

	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			cfg, err := s.loadStoredBangumiConfig(ctx)
			if err != nil || cfg.EncryptedToken == "" || cfg.WritePaused {
				continue
			}
			if s.queue != nil {
				_, err = s.queue.Enqueue(ctx, worker.EnqueueParams{
					Kind:      JobKindBangumiSync,
					DedupeKey: "bangumi_sync:full",
					Payload:   map[string]any{"trigger": "periodic"},
				})
				if err != nil {
					s.logger.Warn("failed to enqueue periodic bangumi sync", "err", err)
				}
			}
		}
	}
}

// ListRecentJobs returns recent background queue jobs for settings diagnostics.
func (s *LibraryService) ListRecentJobs(ctx context.Context, limit int64) ([]domain.JobInfo, error) {
	if s.queue == nil {
		return []domain.JobInfo{}, nil
	}
	rows, err := s.queue.ListRecent(ctx, limit)
	if err != nil {
		return nil, err
	}
	out := make([]domain.JobInfo, 0, len(rows))
	for _, r := range rows {
		out = append(out, toDomainJobInfo(r))
	}
	return out, nil
}

// ListWorks queries the local collection wall in a single SQL query (supporting status,
// media_status, and FTS5 trigram / LIKE search).
func (s *LibraryService) ListWorks(ctx context.Context, filter ListWorksFilter) (domain.WorkListPage, error) {
	if filter.Status != nil && !filter.Status.Valid() {
		return domain.WorkListPage{}, fmt.Errorf("%w: invalid status %q", domain.ErrInvalidArgument, *filter.Status)
	}
	if filter.MediaStatus != nil && !filter.MediaStatus.Valid() {
		return domain.WorkListPage{}, fmt.Errorf("%w: invalid media_status %q", domain.ErrInvalidArgument, *filter.MediaStatus)
	}
	page := filter.Page
	if page < 1 {
		page = 1
	}
	pageSize := filter.PageSize
	if pageSize <= 0 {
		pageSize = defaultPageSize
	}
	if pageSize > maxPageSize {
		pageSize = maxPageSize
	}
	offset := int64((page - 1) * pageSize)

	var statusStr, mediaStatusStr *string
	if filter.Status != nil {
		v := string(*filter.Status)
		statusStr = &v
	}
	if filter.MediaStatus != nil {
		v := string(*filter.MediaStatus)
		mediaStatusStr = &v
	}

	q := strings.TrimSpace(filter.Query)
	var rows []sqlcgen.ListWorksRow
	var total int64
	var err error

	if q != "" && utf8.RuneCountInString(q) >= 3 {
		ftsQuery := quoteFTS5Query(q)
		rows, err = s.store.ListWorksFTS(ctx, store.ListWorksFTSParams{
			FTSQuery:    ftsQuery,
			Status:      statusStr,
			MediaStatus: mediaStatusStr,
			Limit:       int64(pageSize),
			Offset:      offset,
		})
		if err != nil {
			return domain.WorkListPage{}, err
		}
		total, err = s.store.CountWorksFTS(ctx, ftsQuery, statusStr, mediaStatusStr)
		if err != nil {
			return domain.WorkListPage{}, err
		}
	} else {
		var likePattern *string
		if q != "" {
			p := "%" + q + "%"
			likePattern = &p
		}
		rows, err = s.store.Reader().ListWorks(ctx, sqlcgen.ListWorksParams{
			Status:      statusStr,
			MediaStatus: mediaStatusStr,
			LikePattern: likePattern,
			PageLimit:   int64(pageSize),
			PageOffset:  offset,
		})
		if err != nil {
			return domain.WorkListPage{}, fmt.Errorf("list works: %w", err)
		}
		total, err = s.store.Reader().CountWorks(ctx, sqlcgen.CountWorksParams{
			Status:      statusStr,
			MediaStatus: mediaStatusStr,
			LikePattern: likePattern,
		})
		if err != nil {
			return domain.WorkListPage{}, fmt.Errorf("count works: %w", err)
		}
	}

	items := make([]domain.Work, 0, len(rows))
	for _, r := range rows {
		items = append(items, listRowToDomainWork(r))
	}
	return domain.WorkListPage{
		Items:    items,
		Total:    total,
		Page:     page,
		PageSize: pageSize,
	}, nil
}

// RecommendWishWorks returns up to limit (default 3) random works from the local wish list.
func (s *LibraryService) RecommendWishWorks(ctx context.Context, limit int) ([]domain.Work, error) {
	if limit <= 0 || limit > 12 {
		limit = 3
	}
	rows, err := s.store.Reader().ListRandomWishWorks(ctx, int64(limit))
	if err != nil {
		return nil, fmt.Errorf("recommend wish works: %w", err)
	}
	out := make([]domain.Work, 0, len(rows))
	for _, r := range rows {
		out = append(out, randomWishRowToDomainWork(r))
	}
	return out, nil
}

// GetWorkDetail returns a work with its cached episodes, lazily fetching episodes from Bangumi
// if none are cached yet (or when refreshEpisodes is true).
func (s *LibraryService) GetWorkDetail(ctx context.Context, workID string, refreshEpisodes bool) (domain.WorkDetail, error) {
	row, err := s.store.Reader().GetWorkByID(ctx, workID)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.WorkDetail{}, domain.ErrNotFound
		}
		return domain.WorkDetail{}, fmt.Errorf("get work: %w", err)
	}

	epRows, err := s.store.Reader().ListEpisodesByWorkID(ctx, workID)
	if err != nil {
		return domain.WorkDetail{}, fmt.Errorf("list episodes: %w", err)
	}

	if len(epRows) == 0 || refreshEpisodes {
		if client, _, err := s.newClient(ctx); err == nil {
			var fetched []bangumi.EpisodeEntry
			if row.Status != nil {
				fetched, err = client.ListUserSubjectEpisodes(ctx, row.BangumiSubjectID)
			} else {
				fetched, err = client.ListSubjectEpisodes(ctx, row.BangumiSubjectID)
			}
			if err == nil && len(fetched) > 0 {
				nowStr := s.now().UTC().Format(time.RFC3339Nano)
				_ = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
					for _, ep := range fetched {
						if _, err := q.UpsertEpisode(ctx, sqlcgen.UpsertEpisodeParams{
							ID:               domain.NewID(domain.PrefixEpisode),
							WorkID:           row.ID,
							BangumiEpisodeID: ep.ID,
							EpType:           ep.EpType,
							Sort:             ep.Sort,
							Name:             ep.Name,
							NameCn:           ep.NameCN,
							AirDate:          ep.AirDate,
							Status:           string(ep.Status),
							UpdatedAt:        nowStr,
						}); err != nil {
							return err
						}
					}
					return nil
				})
				if reloaded, reloadErr := s.store.Reader().ListEpisodesByWorkID(ctx, workID); reloadErr == nil {
					epRows = reloaded
				}
			}
		}
	}

	episodes := make([]domain.Episode, 0, len(epRows))
	var mainTotal, mainWatched int64
	for _, e := range epRows {
		ep := toDomainEpisode(e)
		episodes = append(episodes, ep)
		if ep.EpType == 0 {
			mainTotal++
			if ep.Status == domain.EpisodeCompleted {
				mainWatched++
			}
		}
	}

	work := workRowToDomainWork(row, mainWatched)
	resource := emptyResourceNote()
	if resRow, resErr := s.store.Reader().GetResourceNoteByWorkID(ctx, workID); resErr == nil {
		resource = resourceNoteRowToDomain(resRow)
	} else if !errors.Is(resErr, sql.ErrNoRows) {
		return domain.WorkDetail{}, fmt.Errorf("get resource note: %w", resErr)
	}
	bindingRows, err := s.store.Reader().ListMediaBindingsByWorkID(ctx, workID)
	if err != nil {
		return domain.WorkDetail{}, fmt.Errorf("list media bindings: %w", err)
	}
	bindings := enrichMediaBindings(ctx, s.store.Reader(), bindingRows)
	return domain.WorkDetail{
		Work:                   work,
		Episodes:               episodes,
		Resource:               resource,
		MediaBindings:          bindings,
		MainEpisodesTotal:      mainTotal,
		MainEpisodesWatched:    mainWatched,
		AllMainEpisodesWatched: mainTotal > 0 && mainWatched >= mainTotal,
	}, nil
}

// SearchBangumi runs a read-only Bangumi anime search (strictly 1 upstream POST, 20 items/page)
// and annotates results with local collection status without writing to SQLite.
func (s *LibraryService) SearchBangumi(ctx context.Context, keyword string, page int) (domain.BangumiSearchResult, error) {
	kw := strings.TrimSpace(keyword)
	if kw == "" {
		return domain.BangumiSearchResult{}, fmt.Errorf("%w: search query is required", domain.ErrInvalidArgument)
	}
	if page < 1 {
		page = 1
	}

	// Search works with or without a Bangumi token (uses token if configured for consistency).
	client, err := s.newClientAllowAnonymous(ctx)
	if err != nil {
		return domain.BangumiSearchResult{}, err
	}

	offset := (page - 1) * bangumi.SearchPageSize
	res, err := client.SearchAnime(ctx, kw, bangumi.SearchPageSize, offset)
	if err != nil {
		return domain.BangumiSearchResult{}, fmt.Errorf("%w: %w", domain.ErrUpstream, err)
	}

	localBySubject := make(map[int64]sqlcgen.Work)
	if len(res.Data) > 0 {
		ids := make([]int64, 0, len(res.Data))
		for _, item := range res.Data {
			ids = append(ids, item.ID)
		}
		localRows, err := s.store.Reader().ListWorksByBangumiSubjectIDs(ctx, ids)
		if err != nil {
			return domain.BangumiSearchResult{}, fmt.Errorf("lookup local works: %w", err)
		}
		for _, w := range localRows {
			localBySubject[w.BangumiSubjectID] = w
		}
	}

	items := make([]domain.BangumiSearchItem, 0, len(res.Data))
	for _, subj := range res.Data {
		item := domain.BangumiSearchItem{
			BangumiSubjectID: subj.ID,
			Name:             subj.Name,
			NameCN:           subj.NameCN,
			ImageURL:         subj.ImageURL,
			Summary:          subj.Summary,
			AirDate:          subj.AirDate,
			TotalEpisodes:    subj.TotalEpisodes,
			Score:            subj.Score,
			Rank:             subj.Rank,
		}
		if local, ok := localBySubject[subj.ID]; ok {
			id := local.ID
			item.LocalWorkID = &id
			if local.Status != nil {
				st := domain.CollectionStatus(*local.Status)
				item.LocalStatus = &st
			}
		}
		items = append(items, item)
	}

	return domain.BangumiSearchResult{
		Items:    items,
		Total:    res.Total,
		Page:     page,
		PageSize: bangumi.SearchPageSize,
	}, nil
}

// SetWorkStatus performs a 0ms optimistic collection status update in a single SQLite transaction
// (update works.status + record work_completed footprint if applicable + enqueue coalesced bangumi_write job).
func (s *LibraryService) SetWorkStatus(ctx context.Context, principal domain.Principal, workID string, status domain.CollectionStatus) (domain.Work, error) {
	if !principal.CanWrite() {
		return domain.Work{}, domain.ErrForbidden
	}
	if !status.Valid() {
		return domain.Work{}, fmt.Errorf("%w: invalid collection status %q", domain.ErrInvalidArgument, status)
	}

	now := s.now().UTC()
	nowStr := now.Format(time.RFC3339Nano)
	statusStr := string(status)

	var updated sqlcgen.Work
	var watched int64
	err := s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		existing, err := q.GetWorkByID(ctx, workID)
		if err != nil {
			if errors.Is(err, sql.ErrNoRows) {
				return domain.ErrNotFound
			}
			return fmt.Errorf("get work: %w", err)
		}

		prevStatus := ""
		if existing.Status != nil {
			prevStatus = *existing.Status
		}

		row, err := q.UpdateWorkStatus(ctx, sqlcgen.UpdateWorkStatusParams{
			Status:      &statusStr,
			CollectedAt: &nowStr,
			UpdatedAt:   nowStr,
			ID:          workID,
		})
		if err != nil {
			return fmt.Errorf("update work status: %w", err)
		}
		updated = row

		if status == domain.StatusCompleted && prevStatus != string(domain.StatusCompleted) && s.footprints != nil {
			if _, err := s.footprints.RecordTx(ctx, q, RecordFootprintInput{
				WorkID:     workID,
				Kind:       domain.FootprintWorkCompleted,
				OccurredAt: now,
				Source:     domain.FootprintSourceWeb,
			}); err != nil {
				return err
			}
		}

		if s.queue != nil {
			if _, err := s.queue.EnqueueTx(ctx, q, worker.EnqueueParams{
				Kind:      JobKindBangumiWrite,
				DedupeKey: "bangumi_write:work:" + workID,
				Payload: bangumiWritePayload{
					Action:           "collection",
					WorkID:           workID,
					BangumiSubjectID: existing.BangumiSubjectID,
					CollectionStatus: status,
				},
			}); err != nil {
				return err
			}
		}

		watched, err = q.CountWatchedMainEpisodesByWorkID(ctx, workID)
		if err != nil {
			return err
		}
		return nil
	})
	if err != nil {
		return domain.Work{}, err
	}
	if s.queue != nil {
		s.queue.Wake()
	}
	return workRowToDomainWork(updated, watched), nil
}

// SetWorkStatusBySubject performs a 0ms optimistic status update by Bangumi subject ID,
// creating the local work cache row if it does not exist yet.
func (s *LibraryService) SetWorkStatusBySubject(ctx context.Context, principal domain.Principal, in SetWorkStatusBySubjectInput) (domain.Work, error) {
	if !principal.CanWrite() {
		return domain.Work{}, domain.ErrForbidden
	}
	if in.BangumiSubjectID <= 0 {
		return domain.Work{}, fmt.Errorf("%w: bangumi_subject_id must be positive", domain.ErrInvalidArgument)
	}
	if !in.Status.Valid() {
		return domain.Work{}, fmt.Errorf("%w: invalid collection status %q", domain.ErrInvalidArgument, in.Status)
	}

	now := s.now().UTC()
	nowStr := now.Format(time.RFC3339Nano)
	statusStr := string(in.Status)

	var updated sqlcgen.Work
	var watched int64
	err := s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		var prevStatus string
		if existing, err := q.GetWorkByBangumiSubjectID(ctx, in.BangumiSubjectID); err == nil && existing.Status != nil {
			prevStatus = *existing.Status
		}

		name := strings.TrimSpace(in.Name)
		if name == "" {
			name = fmt.Sprintf("Subject #%d", in.BangumiSubjectID)
		}

		row, err := q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
			ID:               domain.NewID(domain.PrefixWork),
			BangumiSubjectID: in.BangumiSubjectID,
			Name:             name,
			NameCn:           strings.TrimSpace(in.NameCN),
			ImageUrl:         strings.TrimSpace(in.ImageURL),
			Summary:          strings.TrimSpace(in.Summary),
			AirDate:          strings.TrimSpace(in.AirDate),
			TotalEpisodes:    in.TotalEpisodes,
			Score:            in.Score,
			Rank:             in.Rank,
			Status:           &statusStr,
			CollectedAt:      &nowStr,
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		})
		if err != nil {
			return fmt.Errorf("upsert work: %w", err)
		}
		updated = row

		if in.Status == domain.StatusCompleted && prevStatus != string(domain.StatusCompleted) && s.footprints != nil {
			if _, err := s.footprints.RecordTx(ctx, q, RecordFootprintInput{
				WorkID:     row.ID,
				Kind:       domain.FootprintWorkCompleted,
				OccurredAt: now,
				Source:     domain.FootprintSourceWeb,
			}); err != nil {
				return err
			}
		}

		if s.queue != nil {
			if _, err := s.queue.EnqueueTx(ctx, q, worker.EnqueueParams{
				Kind:      JobKindBangumiWrite,
				DedupeKey: "bangumi_write:work:" + row.ID,
				Payload: bangumiWritePayload{
					Action:           "collection",
					WorkID:           row.ID,
					BangumiSubjectID: row.BangumiSubjectID,
					CollectionStatus: in.Status,
				},
			}); err != nil {
				return err
			}
		}

		watched, err = q.CountWatchedMainEpisodesByWorkID(ctx, row.ID)
		if err != nil {
			return err
		}
		return nil
	})
	if err != nil {
		return domain.Work{}, err
	}
	if s.queue != nil {
		s.queue.Wake()
	}
	return workRowToDomainWork(updated, watched), nil
}

// SetEpisodeStatus performs a 0ms optimistic single-episode status update in one transaction.
func (s *LibraryService) SetEpisodeStatus(ctx context.Context, principal domain.Principal, workID, episodeID string, status domain.EpisodeStatus) (domain.Episode, error) {
	if !principal.CanWrite() {
		return domain.Episode{}, domain.ErrForbidden
	}
	if !status.Valid() {
		return domain.Episode{}, fmt.Errorf("%w: invalid episode status %q", domain.ErrInvalidArgument, status)
	}

	now := s.now().UTC()
	nowStr := now.Format(time.RFC3339Nano)

	var updated sqlcgen.Episode
	err := s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		work, err := q.GetWorkByID(ctx, workID)
		if err != nil {
			if errors.Is(err, sql.ErrNoRows) {
				return domain.ErrNotFound
			}
			return fmt.Errorf("get work: %w", err)
		}

		existingEp, err := q.GetEpisodeByID(ctx, episodeID)
		if err != nil {
			if errors.Is(err, sql.ErrNoRows) {
				return domain.ErrNotFound
			}
			return fmt.Errorf("get episode: %w", err)
		}
		if existingEp.WorkID != workID {
			return domain.ErrNotFound
		}

		row, err := q.UpdateEpisodeStatus(ctx, sqlcgen.UpdateEpisodeStatusParams{
			Status:    string(status),
			UpdatedAt: nowStr,
			ID:        episodeID,
			WorkID:    workID,
		})
		if err != nil {
			return fmt.Errorf("update episode status: %w", err)
		}
		updated = row

		if status == domain.EpisodeCompleted && existingEp.Status != string(domain.EpisodeCompleted) && s.footprints != nil {
			epID := existingEp.ID
			epSort := existingEp.Sort
			if _, err := s.footprints.RecordTx(ctx, q, RecordFootprintInput{
				WorkID:      workID,
				Kind:        domain.FootprintEpisodeWatched,
				EpisodeID:   &epID,
				EpisodeSort: &epSort,
				OccurredAt:  now,
				Source:      domain.FootprintSourceWeb,
			}); err != nil {
				return err
			}
		}

		if s.queue != nil {
			if _, err := s.queue.EnqueueTx(ctx, q, worker.EnqueueParams{
				Kind:      JobKindBangumiWrite,
				DedupeKey: "bangumi_write:ep:" + episodeID,
				Payload: bangumiWritePayload{
					Action:           "episode",
					WorkID:           workID,
					BangumiSubjectID: work.BangumiSubjectID,
					EpisodeID:        episodeID,
					BangumiEpisodeID: existingEp.BangumiEpisodeID,
					EpisodeStatus:    status,
				},
			}); err != nil {
				return err
			}
		}
		return nil
	})
	if err != nil {
		return domain.Episode{}, err
	}
	if s.queue != nil {
		s.queue.Wake()
	}
	return toDomainEpisode(updated), nil
}

// MarkEpisodesUpTo marks all main episodes (ep_type=0) with sort <= upToSort as completed
// in a single transaction, recording footprints and enqueuing a single batch Bangumi write.
func (s *LibraryService) MarkEpisodesUpTo(ctx context.Context, principal domain.Principal, workID string, upToSort float64) ([]domain.Episode, error) {
	if !principal.CanWrite() {
		return nil, domain.ErrForbidden
	}
	if upToSort <= 0 {
		return nil, fmt.Errorf("%w: up_to_sort must be positive", domain.ErrInvalidArgument)
	}

	now := s.now().UTC()
	nowStr := now.Format(time.RFC3339Nano)

	var result []domain.Episode
	enqueued := false

	err := s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		work, err := q.GetWorkByID(ctx, workID)
		if err != nil {
			if errors.Is(err, sql.ErrNoRows) {
				return domain.ErrNotFound
			}
			return fmt.Errorf("get work: %w", err)
		}

		epRows, err := q.ListEpisodesByWorkID(ctx, workID)
		if err != nil {
			return fmt.Errorf("list episodes: %w", err)
		}

		var changedBangumiIDs []int64
		var changedSingleEp sqlcgen.Episode
		result = make([]domain.Episode, 0, len(epRows))

		for _, ep := range epRows {
			if ep.EpType == 0 && ep.Sort <= upToSort && ep.Status != string(domain.EpisodeCompleted) {
				updated, err := q.UpdateEpisodeStatus(ctx, sqlcgen.UpdateEpisodeStatusParams{
					Status:    string(domain.EpisodeCompleted),
					UpdatedAt: nowStr,
					ID:        ep.ID,
					WorkID:    workID,
				})
				if err != nil {
					return fmt.Errorf("update episode %s: %w", ep.ID, err)
				}
				ep = updated
				changedBangumiIDs = append(changedBangumiIDs, ep.BangumiEpisodeID)
				changedSingleEp = ep

				if s.footprints != nil {
					epID := ep.ID
					epSort := ep.Sort
					if _, err := s.footprints.RecordTx(ctx, q, RecordFootprintInput{
						WorkID:      workID,
						Kind:        domain.FootprintEpisodeWatched,
						EpisodeID:   &epID,
						EpisodeSort: &epSort,
						OccurredAt:  now,
						Source:      domain.FootprintSourceWeb,
					}); err != nil {
						return err
					}
				}
			}
			result = append(result, toDomainEpisode(ep))
		}

		if len(changedBangumiIDs) > 0 && s.queue != nil {
			payload := bangumiWritePayload{
				WorkID:           workID,
				BangumiSubjectID: work.BangumiSubjectID,
				EpisodeStatus:    domain.EpisodeCompleted,
			}
			dedupeKey := "bangumi_write:ep_batch:" + workID
			if len(changedBangumiIDs) == 1 {
				payload.Action = "episode"
				payload.EpisodeID = changedSingleEp.ID
				payload.BangumiEpisodeID = changedSingleEp.BangumiEpisodeID
				dedupeKey = "bangumi_write:ep:" + changedSingleEp.ID
			} else {
				payload.Action = "episodes_batch"
				payload.BangumiEpIDs = changedBangumiIDs
			}
			if _, err := s.queue.EnqueueTx(ctx, q, worker.EnqueueParams{
				Kind:      JobKindBangumiWrite,
				DedupeKey: dedupeKey,
				Payload:   payload,
			}); err != nil {
				return err
			}
			enqueued = true
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	if enqueued && s.queue != nil {
		s.queue.Wake()
	}
	return result, nil
}

// --- Worker handlers ---

func (s *LibraryService) handleBangumiWriteJob(ctx context.Context, raw json.RawMessage) error {
	var payload bangumiWritePayload
	if err := json.Unmarshal(raw, &payload); err != nil {
		return &worker.PermanentError{Err: fmt.Errorf("invalid bangumi_write payload: %w", err)}
	}

	client, cfg, err := s.newClient(ctx)
	if err != nil {
		if errors.Is(err, domain.ErrBangumiNotConfigured) {
			return &worker.PermanentError{Err: err}
		}
		return err
	}
	if cfg.WritePaused {
		return &worker.RetryAfterError{
			Delay: 5 * time.Minute,
			Err:   domain.ErrBangumiAuthPaused,
		}
	}

	var writeErr error
	switch payload.Action {
	case "collection":
		writeErr = client.UpsertCollection(ctx, payload.BangumiSubjectID, payload.CollectionStatus)
	case "episode":
		writeErr = client.UpdateEpisode(ctx, payload.BangumiEpisodeID, payload.EpisodeStatus)
	case "episodes_batch":
		writeErr = client.BatchUpdateEpisodes(ctx, payload.BangumiSubjectID, payload.BangumiEpIDs, payload.EpisodeStatus)
	default:
		return &worker.PermanentError{Err: fmt.Errorf("unknown bangumi_write action %q", payload.Action)}
	}

	if writeErr == nil {
		return nil
	}
	return s.classifyBangumiJobError(ctx, writeErr)
}

func (s *LibraryService) handleBangumiSyncJob(ctx context.Context, _ json.RawMessage) error {
	client, cfg, err := s.newClient(ctx)
	if err != nil {
		if errors.Is(err, domain.ErrBangumiNotConfigured) {
			return &worker.PermanentError{Err: err}
		}
		return err
	}
	if cfg.WritePaused {
		return &worker.RetryAfterError{
			Delay: 5 * time.Minute,
			Err:   domain.ErrBangumiAuthPaused,
		}
	}

	username := cfg.Username
	if cached := s.getCachedUser(); cached != nil && cached.Username != "" {
		username = cached.Username
	}
	if username == "" {
		me, err := client.GetMe(ctx)
		if err != nil {
			return s.classifyBangumiJobError(ctx, err)
		}
		s.setCachedUser(&me)
		username = me.Username
		cfg.UserID = me.ID
		cfg.Username = me.Username
		cfg.Nickname = me.Nickname
	}

	entries, err := client.ListAllAnimeCollections(ctx, username)
	if err != nil {
		cfg.LastSyncError = err.Error()
		_ = s.saveStoredBangumiConfig(ctx, cfg)
		return s.classifyBangumiJobError(ctx, err)
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	seenSubjects := make(map[int64]struct{}, len(entries))

	// IMPORTANT (A04): Full Bangumi sync NEVER inserts footprints for historical completed works!
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		for _, entry := range entries {
			seenSubjects[entry.SubjectID] = struct{}{}
			stStr := string(entry.Status)
			var bgmUpdated *string
			if entry.UpdatedAt != nil {
				u := entry.UpdatedAt.UTC().Format(time.RFC3339Nano)
				bgmUpdated = &u
			}
			if _, err := q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
				ID:               domain.NewID(domain.PrefixWork),
				BangumiSubjectID: entry.SubjectID,
				Name:             entry.Subject.Name,
				NameCn:           entry.Subject.NameCN,
				ImageUrl:         entry.Subject.ImageURL,
				Summary:          entry.Subject.Summary,
				AirDate:          entry.Subject.AirDate,
				TotalEpisodes:    entry.Subject.TotalEpisodes,
				Score:            entry.Subject.Score,
				Rank:             entry.Subject.Rank,
				Status:           &stStr,
				CollectedAt:      bgmUpdated,
				BangumiUpdatedAt: bgmUpdated,
				CreatedAt:        nowStr,
				UpdatedAt:        nowStr,
			}); err != nil {
				return err
			}
		}

		// Clear status for works removed from Bangumi collection while keeping local notes/bindings.
		existingCollected, err := q.ListCollectedBangumiSubjectIDs(ctx)
		if err != nil {
			return err
		}
		for _, sid := range existingCollected {
			if _, stillPresent := seenSubjects[sid]; !stillPresent {
				if err := q.ClearWorkStatusBySubjectID(ctx, sqlcgen.ClearWorkStatusBySubjectIDParams{
					UpdatedAt:        nowStr,
					BangumiSubjectID: sid,
				}); err != nil {
					return err
				}
			}
		}
		return nil
	})
	if err != nil {
		return fmt.Errorf("commit bangumi sync: %w", err)
	}

	cfg.InitialSyncDone = true
	cfg.LastSyncAt = nowStr
	cfg.LastSyncError = ""
	if err := s.saveStoredBangumiConfig(ctx, cfg); err != nil {
		return err
	}
	return nil
}

func (s *LibraryService) classifyBangumiJobError(ctx context.Context, err error) error {
	if apiErr, ok := bangumi.IsAPIError(err); ok {
		if apiErr.IsUnauthorized() {
			if cfg, loadErr := s.loadStoredBangumiConfig(ctx); loadErr == nil {
				cfg.WritePaused = true
				cfg.WritePausedReason = apiErr.Error()
				_ = s.saveStoredBangumiConfig(ctx, cfg)
			}
			return &worker.RetryAfterError{
				Delay: 10 * time.Minute,
				Err:   err,
			}
		}
		if apiErr.IsRateLimited() {
			return &worker.RetryAfterError{
				Delay: apiErr.RetryAfter,
				Err:   err,
			}
		}
		if apiErr.StatusCode >= 400 && apiErr.StatusCode < 500 {
			return &worker.PermanentError{Err: err}
		}
	}
	return err
}

// --- Internal helpers ---

func (s *LibraryService) newClient(ctx context.Context) (BangumiClient, storedBangumiConfig, error) {
	cfg, err := s.loadStoredBangumiConfig(ctx)
	if err != nil {
		return nil, storedBangumiConfig{}, err
	}
	if cfg.EncryptedToken == "" {
		return nil, cfg, domain.ErrBangumiNotConfigured
	}
	token, err := s.box.DecryptString(cfg.EncryptedToken)
	if err != nil {
		return nil, cfg, fmt.Errorf("decrypt bangumi token: %w", err)
	}
	proxyCfg, err := s.settings.GetDecryptedProxyConfig(ctx)
	if err != nil {
		return nil, cfg, err
	}
	client, err := s.clientFactory(token, proxyCfg)
	if err != nil {
		return nil, cfg, err
	}
	return client, cfg, nil
}

func (s *LibraryService) newClientAllowAnonymous(ctx context.Context) (BangumiClient, error) {
	token := ""
	if cfg, err := s.loadStoredBangumiConfig(ctx); err == nil && cfg.EncryptedToken != "" {
		if plain, decErr := s.box.DecryptString(cfg.EncryptedToken); decErr == nil {
			token = plain
		}
	}
	proxyCfg, err := s.settings.GetDecryptedProxyConfig(ctx)
	if err != nil {
		return nil, err
	}
	return s.clientFactory(token, proxyCfg)
}

func (s *LibraryService) loadStoredBangumiConfig(ctx context.Context) (storedBangumiConfig, error) {
	row, err := s.store.Reader().GetSetting(ctx, settingKeyBangumiConfig)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return storedBangumiConfig{}, nil
		}
		return storedBangumiConfig{}, fmt.Errorf("get bangumi config: %w", err)
	}
	var cfg storedBangumiConfig
	if err := json.Unmarshal([]byte(row.ValueJson), &cfg); err != nil {
		return storedBangumiConfig{}, fmt.Errorf("decode bangumi config: %w", err)
	}
	return cfg, nil
}

func (s *LibraryService) saveStoredBangumiConfig(ctx context.Context, cfg storedBangumiConfig) error {
	raw, err := json.Marshal(cfg)
	if err != nil {
		return fmt.Errorf("marshal bangumi config: %w", err)
	}
	return s.store.Writer().UpsertSetting(ctx, sqlcgen.UpsertSettingParams{
		Key:       settingKeyBangumiConfig,
		ValueJson: string(raw),
		UpdatedAt: s.now().UTC().Format(time.RFC3339Nano),
	})
}

func (s *LibraryService) getCachedUser() *bangumi.User {
	s.idMu.RLock()
	defer s.idMu.RUnlock()
	if s.cachedUser == nil {
		return nil
	}
	u := *s.cachedUser
	return &u
}

func (s *LibraryService) setCachedUser(u *bangumi.User) {
	s.idMu.Lock()
	defer s.idMu.Unlock()
	if u == nil {
		s.cachedUser = nil
		return
	}
	copyU := *u
	s.cachedUser = &copyU
}

func quoteFTS5Query(q string) string {
	escaped := strings.ReplaceAll(q, `"`, `""`)
	return `"` + escaped + `"`
}

func workRowToDomainWork(w sqlcgen.Work, watched int64) domain.Work {
	var st *domain.CollectionStatus
	if w.Status != nil {
		v := domain.CollectionStatus(*w.Status)
		st = &v
	}
	return domain.Work{
		ID:               w.ID,
		BangumiSubjectID: w.BangumiSubjectID,
		Name:             w.Name,
		NameCN:           w.NameCn,
		ImageURL:         w.ImageUrl,
		Summary:          w.Summary,
		AirDate:          w.AirDate,
		TotalEpisodes:    w.TotalEpisodes,
		WatchedEpisodes:  watched,
		Score:            w.Score,
		Rank:             w.Rank,
		Status:           st,
		CollectedAt:      parseOptionalTime(w.CollectedAt),
		BangumiUpdatedAt: parseOptionalTime(w.BangumiUpdatedAt),
		TMDBOverride:     w.TmdbOverride,
		TMDBResolved:     w.TmdbResolved,
		MediaStatus:      domain.MediaStatus(w.MediaStatus),
		CreatedAt:        parseTimeOrZero(w.CreatedAt),
		UpdatedAt:        parseTimeOrZero(w.UpdatedAt),
	}
}

func listRowToDomainWork(w sqlcgen.ListWorksRow) domain.Work {
	var st *domain.CollectionStatus
	if w.Status != nil {
		v := domain.CollectionStatus(*w.Status)
		st = &v
	}
	return domain.Work{
		ID:               w.ID,
		BangumiSubjectID: w.BangumiSubjectID,
		Name:             w.Name,
		NameCN:           w.NameCn,
		ImageURL:         w.ImageUrl,
		Summary:          w.Summary,
		AirDate:          w.AirDate,
		TotalEpisodes:    w.TotalEpisodes,
		WatchedEpisodes:  w.WatchedEpisodes,
		Score:            w.Score,
		Rank:             w.Rank,
		Status:           st,
		CollectedAt:      parseOptionalTime(w.CollectedAt),
		BangumiUpdatedAt: parseOptionalTime(w.BangumiUpdatedAt),
		TMDBOverride:     w.TmdbOverride,
		TMDBResolved:     w.TmdbResolved,
		MediaStatus:      domain.MediaStatus(w.MediaStatus),
		CreatedAt:        parseTimeOrZero(w.CreatedAt),
		UpdatedAt:        parseTimeOrZero(w.UpdatedAt),
	}
}

func randomWishRowToDomainWork(w sqlcgen.ListRandomWishWorksRow) domain.Work {
	var st *domain.CollectionStatus
	if w.Status != nil {
		v := domain.CollectionStatus(*w.Status)
		st = &v
	}
	return domain.Work{
		ID:               w.ID,
		BangumiSubjectID: w.BangumiSubjectID,
		Name:             w.Name,
		NameCN:           w.NameCn,
		ImageURL:         w.ImageUrl,
		Summary:          w.Summary,
		AirDate:          w.AirDate,
		TotalEpisodes:    w.TotalEpisodes,
		WatchedEpisodes:  w.WatchedEpisodes,
		Score:            w.Score,
		Rank:             w.Rank,
		Status:           st,
		CollectedAt:      parseOptionalTime(w.CollectedAt),
		BangumiUpdatedAt: parseOptionalTime(w.BangumiUpdatedAt),
		TMDBOverride:     w.TmdbOverride,
		TMDBResolved:     w.TmdbResolved,
		MediaStatus:      domain.MediaStatus(w.MediaStatus),
		CreatedAt:        parseTimeOrZero(w.CreatedAt),
		UpdatedAt:        parseTimeOrZero(w.UpdatedAt),
	}
}

func toDomainEpisode(e sqlcgen.Episode) domain.Episode {
	return domain.Episode{
		ID:               e.ID,
		WorkID:           e.WorkID,
		BangumiEpisodeID: e.BangumiEpisodeID,
		EpType:           e.EpType,
		Sort:             e.Sort,
		Name:             e.Name,
		NameCN:           e.NameCn,
		AirDate:          e.AirDate,
		Status:           domain.EpisodeStatus(e.Status),
		UpdatedAt:        parseTimeOrZero(e.UpdatedAt),
	}
}

func toDomainJobInfo(j sqlcgen.Job) domain.JobInfo {
	return domain.JobInfo{
		ID:          j.ID,
		Kind:        j.Kind,
		DedupeKey:   j.DedupeKey,
		State:       domain.JobState(j.State),
		Attempts:    j.Attempts,
		MaxAttempts: j.MaxAttempts,
		RunAfter:    parseTimeOrZero(j.RunAfter),
		LastError:   j.LastError,
		CreatedAt:   parseTimeOrZero(j.CreatedAt),
		UpdatedAt:   parseTimeOrZero(j.UpdatedAt),
	}
}

func parseOptionalTime(s *string) *time.Time {
	if s == nil || *s == "" {
		return nil
	}
	t := parseTimeOrZero(*s)
	if t.IsZero() {
		return nil
	}
	return &t
}
