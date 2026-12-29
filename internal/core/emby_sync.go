package core

import (
	"context"
	"crypto/rand"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"math"
	"regexp"
	"sort"
	"strings"
	"time"
	"unicode"

	"golang.org/x/text/unicode/norm"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/adapter/emby"
	"github.com/ogas1024/anitrace/internal/adapter/tmdb"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/mapping"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
	"github.com/ogas1024/anitrace/internal/worker"
)

const (
	settingKeyEmbyConfig = "emby_config"
	settingKeyTMDBConfig = "tmdb_config"

	JobKindEmbySync      = "emby_sync"
	JobKindEmbyWatchPoll = "emby_watch_poll"

	embyWebhookPath         = "/api/v1/integrations/emby/webhook"
	defaultEmbySyncInterval = 6 * time.Hour
	defaultWatchPollMinutes = 5
	anchorToleranceDays     = 14
)

// EmbyClient abstracts the read-only intranet Emby adapter for testability.
type EmbyClient interface {
	GetServerInfo(ctx context.Context) (emby.ServerInfo, error)
	ListLibraries(ctx context.Context) ([]emby.LibraryFolder, error)
	ListUsers(ctx context.Context) ([]emby.User, error)
	ListLibrarySnapshot(ctx context.Context, serverID string, libraryIDs []string) ([]emby.Item, error)
	ListUserPlayedItems(ctx context.Context, serverID, userID string, libraryIDs []string) ([]emby.Item, error)
}

// EmbyClientFactory builds a direct intranet EmbyClient from base URL and API key.
type EmbyClientFactory func(baseURL, apiKey string) (EmbyClient, error)

// TMDBClient abstracts the optional TMDB v3 adapter for testability.
type TMDBClient interface {
	Validate(ctx context.Context) error
	SearchMulti(ctx context.Context, query string) (tmdb.SearchPage, error)
}

// TMDBClientFactory builds an optional TMDBClient given API key and outbound proxy config.
type TMDBClientFactory func(apiKey string, proxy domain.OutboundProxyConfig) (TMDBClient, error)

type storedEmbyConfig struct {
	BaseURL             string   `json:"base_url"`
	EncryptedAPIKey     string   `json:"encrypted_api_key"`
	ServerID            string   `json:"server_id"`
	ServerName          string   `json:"server_name"`
	LibraryIDs          []string `json:"library_ids"`
	WatchSyncEnabled    bool     `json:"watch_sync_enabled"`
	WatchUserID         string   `json:"watch_user_id"`
	WatchUserName       string   `json:"watch_user_name"`
	WatchBaselineDone   bool     `json:"watch_baseline_done"`
	WatchPollMinutes    int      `json:"watch_poll_minutes"`
	EncryptedWebhookSec string   `json:"encrypted_webhook_secret"`
	LastSyncAt          string   `json:"last_sync_at,omitempty"`
	LastSyncOK          bool     `json:"last_sync_ok"`
	LastSyncError       string   `json:"last_sync_error,omitempty"`
	LastWatchPollAt     string   `json:"last_watch_poll_at,omitempty"`
	LastWatchPollError  string   `json:"last_watch_poll_error,omitempty"`
}

type storedTMDBConfig struct {
	EncryptedAPIKey string `json:"encrypted_api_key"`
	UpdatedAt       string `json:"updated_at,omitempty"`
}

// ConfigureEmbyInput configures or updates the intranet Emby server connection and watch sync options.
type ConfigureEmbyInput struct {
	BaseURL          string
	APIKey           string // Optional when updating an already-connected server (empty preserves existing key)
	LibraryIDs       []string
	WatchSyncEnabled *bool
	WatchUserID      *string
	WatchPollMinutes *int
}

// ManualMediaBindingInput represents a single user-selected Movie or Season (+ optional episode range) binding.
type ManualMediaBindingInput struct {
	EmbyItemID   string
	Kind         domain.MediaBindingKind
	EpisodeStart *int64
	EpisodeEnd   *int64
}

// EmbyOptions tunes EmbyService dependencies and background intervals.
type EmbyOptions struct {
	EmbyClientFactory EmbyClientFactory
	TMDBClientFactory TMDBClientFactory
	MappingTable      *mapping.Table
	SyncInterval      time.Duration
	Logger            *slog.Logger
	Now               func() time.Time
}

// EmbyService manages Emby library snapshot sync, 3-tier matching, visual manual binding,
// optional TMDB lookup, and one-way UserData.Played watch sync + webhook wakeup.
type EmbyService struct {
	store             *store.Store
	box               *crypto.Box
	settings          *SettingsService
	queue             *worker.Queue
	footprints        *FootprintService
	embyClientFactory EmbyClientFactory
	tmdbClientFactory TMDBClientFactory
	mappingTable      *mapping.Table
	syncInterval      time.Duration
	logger            *slog.Logger
	now               func() time.Time
}

// NewEmbyService constructs an EmbyService and registers emby_sync and emby_watch_poll worker handlers.
func NewEmbyService(
	st *store.Store,
	box *crypto.Box,
	settings *SettingsService,
	queue *worker.Queue,
	footprints *FootprintService,
	opts EmbyOptions,
) *EmbyService {
	embyFactory := opts.EmbyClientFactory
	if embyFactory == nil {
		embyFactory = func(baseURL, apiKey string) (EmbyClient, error) {
			return emby.NewClient(emby.Options{
				BaseURL: baseURL,
				APIKey:  apiKey,
			})
		}
	}
	tmdbFactory := opts.TMDBClientFactory
	if tmdbFactory == nil {
		tmdbFactory = func(apiKey string, proxy domain.OutboundProxyConfig) (TMDBClient, error) {
			return tmdb.NewClient(tmdb.Options{
				APIKey: apiKey,
				Proxy:  proxy,
			})
		}
	}
	mapTbl := opts.MappingTable
	if mapTbl == nil {
		mapTbl = mapping.Default()
	}
	syncInterval := opts.SyncInterval
	if syncInterval <= 0 {
		syncInterval = defaultEmbySyncInterval
	}
	logger := opts.Logger
	if logger == nil {
		logger = slog.Default()
	}
	nowFn := opts.Now
	if nowFn == nil {
		nowFn = func() time.Time { return time.Now().UTC() }
	}

	svc := &EmbyService{
		store:             st,
		box:               box,
		settings:          settings,
		queue:             queue,
		footprints:        footprints,
		embyClientFactory: embyFactory,
		tmdbClientFactory: tmdbFactory,
		mappingTable:      mapTbl,
		syncInterval:      syncInterval,
		logger:            logger,
		now:               nowFn,
	}

	if queue != nil {
		queue.Register(JobKindEmbySync, svc.handleEmbySyncJob)
		queue.Register(JobKindEmbyWatchPoll, svc.handleEmbyWatchPollJob)
	}
	return svc
}

// --- Configuration & Status (Admin Session Only for mutations) ---

// GetEmbyStatus returns non-secret Emby connection and sync status.
func (s *EmbyService) GetEmbyStatus(ctx context.Context) (domain.EmbyConfigStatus, error) {
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return domain.EmbyConfigStatus{}, err
	}
	return toEmbyConfigStatus(cfg, ""), nil
}

// ConfigureEmby validates connectivity to Emby, encrypts the API key and webhook secret at rest,
// and enqueues an Emby library snapshot sync (and watch poll if enabled).
func (s *EmbyService) ConfigureEmby(ctx context.Context, principal domain.Principal, in ConfigureEmbyInput) (domain.EmbyConfigStatus, error) {
	if !principal.IsSession() {
		return domain.EmbyConfigStatus{}, domain.ErrForbidden
	}

	existing, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return domain.EmbyConfigStatus{}, err
	}

	baseURLRaw := strings.TrimSpace(in.BaseURL)
	if baseURLRaw == "" {
		baseURLRaw = existing.BaseURL
	}
	normalizedBase, err := emby.NormalizeBaseURL(baseURLRaw)
	if err != nil {
		return domain.EmbyConfigStatus{}, err
	}
	// Store user-friendly base URL without duplicate /emby suffix if original didn't have it,
	// while using normalizedBase for the adapter.
	displayBase := strings.TrimSuffix(normalizedBase, "/emby")

	plainAPIKey := strings.TrimSpace(in.APIKey)
	if plainAPIKey == "" {
		if existing.EncryptedAPIKey == "" {
			return domain.EmbyConfigStatus{}, fmt.Errorf("%w: emby api_key is required", domain.ErrInvalidArgument)
		}
		plainAPIKey, err = s.box.DecryptString(existing.EncryptedAPIKey)
		if err != nil {
			return domain.EmbyConfigStatus{}, fmt.Errorf("decrypt existing emby api key: %w", err)
		}
	}

	client, err := s.embyClientFactory(normalizedBase, plainAPIKey)
	if err != nil {
		return domain.EmbyConfigStatus{}, err
	}

	info, err := client.GetServerInfo(ctx)
	if err != nil {
		if apiErr, ok := emby.IsAPIError(err); ok && apiErr.IsUnauthorized() {
			return domain.EmbyConfigStatus{}, fmt.Errorf("%w: invalid emby API key", domain.ErrInvalidArgument)
		}
		return domain.EmbyConfigStatus{}, fmt.Errorf("%w: validate emby server: %w", domain.ErrUpstream, err)
	}

	// Validate library IDs whitelist if provided.
	libs, err := client.ListLibraries(ctx)
	if err != nil {
		return domain.EmbyConfigStatus{}, fmt.Errorf("%w: list emby libraries: %w", domain.ErrUpstream, err)
	}
	availableLibs := make(map[string]struct{}, len(libs))
	for _, l := range libs {
		availableLibs[l.ID] = struct{}{}
	}
	libraryIDs := existing.LibraryIDs
	if in.LibraryIDs != nil {
		cleaned := make([]string, 0, len(in.LibraryIDs))
		seen := make(map[string]struct{}, len(in.LibraryIDs))
		for _, id := range in.LibraryIDs {
			id = strings.TrimSpace(id)
			if id == "" {
				continue
			}
			if _, ok := availableLibs[id]; !ok {
				return domain.EmbyConfigStatus{}, fmt.Errorf("%w: emby library %q not found", domain.ErrInvalidArgument, id)
			}
			if _, dup := seen[id]; !dup {
				seen[id] = struct{}{}
				cleaned = append(cleaned, id)
			}
		}
		libraryIDs = cleaned
	}

	watchEnabled := existing.WatchSyncEnabled
	if in.WatchSyncEnabled != nil {
		watchEnabled = *in.WatchSyncEnabled
	}
	watchUserID := existing.WatchUserID
	watchUserName := existing.WatchUserName
	if in.WatchUserID != nil {
		watchUserID = strings.TrimSpace(*in.WatchUserID)
		watchUserName = ""
	}
	if watchUserID != "" {
		users, uErr := client.ListUsers(ctx)
		if uErr != nil {
			return domain.EmbyConfigStatus{}, fmt.Errorf("%w: list emby users: %w", domain.ErrUpstream, uErr)
		}
		found := false
		for _, u := range users {
			if u.ID == watchUserID {
				watchUserName = u.Name
				found = true
				break
			}
		}
		if !found {
			return domain.EmbyConfigStatus{}, fmt.Errorf("%w: emby user %q not found", domain.ErrInvalidArgument, watchUserID)
		}
	}
	if watchEnabled && watchUserID == "" {
		return domain.EmbyConfigStatus{}, fmt.Errorf("%w: watch_user_id is required when watch_sync_enabled is true", domain.ErrInvalidArgument)
	}

	pollMinutes := existing.WatchPollMinutes
	if pollMinutes <= 0 {
		pollMinutes = defaultWatchPollMinutes
	}
	if in.WatchPollMinutes != nil {
		if *in.WatchPollMinutes < 1 || *in.WatchPollMinutes > 1440 {
			return domain.EmbyConfigStatus{}, fmt.Errorf("%w: watch_poll_minutes must be between 1 and 1440", domain.ErrInvalidArgument)
		}
		pollMinutes = *in.WatchPollMinutes
	}

	encKey, err := s.box.EncryptString(plainAPIKey)
	if err != nil {
		return domain.EmbyConfigStatus{}, fmt.Errorf("encrypt emby api key: %w", err)
	}

	// Generate webhook secret once if not set yet.
	plainWebhookSecret := ""
	encWebhookSec := existing.EncryptedWebhookSec
	if encWebhookSec == "" {
		plainWebhookSecret, err = generateRandomHex(32)
		if err != nil {
			return domain.EmbyConfigStatus{}, fmt.Errorf("generate webhook secret: %w", err)
		}
		encWebhookSec, err = s.box.EncryptString(plainWebhookSecret)
		if err != nil {
			return domain.EmbyConfigStatus{}, fmt.Errorf("encrypt webhook secret: %w", err)
		}
	}

	// Reset watch baseline whenever enabling watch sync, changing user, or changing Emby server.
	baselineDone := existing.WatchBaselineDone
	if !existing.WatchSyncEnabled && watchEnabled {
		baselineDone = false
	}
	if existing.WatchUserID != watchUserID || existing.ServerID != info.ID {
		baselineDone = false
	}

	updated := storedEmbyConfig{
		BaseURL:             displayBase,
		EncryptedAPIKey:     encKey,
		ServerID:            info.ID,
		ServerName:          info.ServerName,
		LibraryIDs:          libraryIDs,
		WatchSyncEnabled:    watchEnabled,
		WatchUserID:         watchUserID,
		WatchUserName:       watchUserName,
		WatchBaselineDone:   baselineDone,
		WatchPollMinutes:    pollMinutes,
		EncryptedWebhookSec: encWebhookSec,
		LastSyncAt:          existing.LastSyncAt,
		LastSyncOK:          existing.LastSyncOK,
		LastSyncError:       "",
		LastWatchPollAt:     existing.LastWatchPollAt,
		LastWatchPollError:  "",
	}
	if err := s.saveStoredEmbyConfig(ctx, updated); err != nil {
		return domain.EmbyConfigStatus{}, err
	}

	if s.queue != nil {
		_, _ = s.queue.Enqueue(ctx, worker.EnqueueParams{
			Kind:      JobKindEmbySync,
			DedupeKey: "emby_sync:full",
			Payload:   map[string]any{"trigger": "configure"},
		})
		if watchEnabled {
			_, _ = s.queue.Enqueue(ctx, worker.EnqueueParams{
				Kind:      JobKindEmbyWatchPoll,
				DedupeKey: "emby_watch_poll:active",
				Payload:   map[string]any{"trigger": "configure"},
			})
		}
	}

	return toEmbyConfigStatus(updated, plainWebhookSecret), nil
}

// DisconnectEmby removes Emby credentials and marks collected works' media_status as unknown
// while preserving local manual bindings and footprints.
func (s *EmbyService) DisconnectEmby(ctx context.Context, principal domain.Principal) error {
	if !principal.IsSession() {
		return domain.ErrForbidden
	}
	existing, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return err
	}
	existing.EncryptedAPIKey = ""
	existing.WatchSyncEnabled = false
	existing.WatchBaselineDone = false
	existing.LastSyncOK = false
	existing.LastSyncError = ""
	existing.LastWatchPollError = ""

	if err := s.saveStoredEmbyConfig(ctx, existing); err != nil {
		return err
	}
	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	return s.store.Writer().SetAllWorksMediaStatusUnknown(ctx, nowStr)
}

// RotateWebhookSecret generates a new Emby webhook secret and returns it once (admin session only).
func (s *EmbyService) RotateWebhookSecret(ctx context.Context, principal domain.Principal) (domain.EmbyConfigStatus, error) {
	if !principal.IsSession() {
		return domain.EmbyConfigStatus{}, domain.ErrForbidden
	}
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return domain.EmbyConfigStatus{}, err
	}
	if cfg.EncryptedAPIKey == "" {
		return domain.EmbyConfigStatus{}, domain.ErrEmbyNotConfigured
	}
	plain, err := generateRandomHex(32)
	if err != nil {
		return domain.EmbyConfigStatus{}, fmt.Errorf("generate webhook secret: %w", err)
	}
	enc, err := s.box.EncryptString(plain)
	if err != nil {
		return domain.EmbyConfigStatus{}, fmt.Errorf("encrypt webhook secret: %w", err)
	}
	cfg.EncryptedWebhookSec = enc
	if err := s.saveStoredEmbyConfig(ctx, cfg); err != nil {
		return domain.EmbyConfigStatus{}, err
	}
	return toEmbyConfigStatus(cfg, plain), nil
}

// ListEmbyLibraries fetches available media folders from the configured Emby server.
func (s *EmbyService) ListEmbyLibraries(ctx context.Context, principal domain.Principal) ([]domain.EmbyLibraryInfo, error) {
	if !principal.IsSession() {
		return nil, domain.ErrForbidden
	}
	client, _, err := s.newEmbyClient(ctx)
	if err != nil {
		return nil, err
	}
	libs, err := client.ListLibraries(ctx)
	if err != nil {
		return nil, fmt.Errorf("%w: %w", domain.ErrUpstream, err)
	}
	out := make([]domain.EmbyLibraryInfo, 0, len(libs))
	for _, l := range libs {
		out = append(out, domain.EmbyLibraryInfo{
			ID:             l.ID,
			Name:           l.Name,
			CollectionType: l.CollectionType,
		})
	}
	return out, nil
}

// ListEmbyUsers fetches available users from the configured Emby server.
func (s *EmbyService) ListEmbyUsers(ctx context.Context, principal domain.Principal) ([]domain.EmbyUserInfo, error) {
	if !principal.IsSession() {
		return nil, domain.ErrForbidden
	}
	client, _, err := s.newEmbyClient(ctx)
	if err != nil {
		return nil, err
	}
	users, err := client.ListUsers(ctx)
	if err != nil {
		return nil, fmt.Errorf("%w: %w", domain.ErrUpstream, err)
	}
	out := make([]domain.EmbyUserInfo, 0, len(users))
	for _, u := range users {
		out = append(out, domain.EmbyUserInfo{ID: u.ID, Name: u.Name})
	}
	return out, nil
}

// --- Optional TMDB Configuration ---

// GetTMDBStatus returns whether an optional TMDB API key is configured.
func (s *EmbyService) GetTMDBStatus(ctx context.Context) (domain.TMDBConfigStatus, error) {
	cfg, err := s.loadStoredTMDBConfig(ctx)
	if err != nil {
		return domain.TMDBConfigStatus{}, err
	}
	st := domain.TMDBConfigStatus{
		Configured: cfg.EncryptedAPIKey != "",
	}
	if cfg.UpdatedAt != "" {
		if t, err := time.Parse(time.RFC3339Nano, cfg.UpdatedAt); err == nil {
			u := t.UTC()
			st.UpdatedAt = &u
		}
	}
	return st, nil
}

// ConfigureTMDB validates and encrypts an optional TMDB v3 API key / Read Access Token.
func (s *EmbyService) ConfigureTMDB(ctx context.Context, principal domain.Principal, apiKey string) (domain.TMDBConfigStatus, error) {
	if !principal.IsSession() {
		return domain.TMDBConfigStatus{}, domain.ErrForbidden
	}
	apiKey = strings.TrimSpace(apiKey)
	if apiKey == "" {
		return domain.TMDBConfigStatus{}, fmt.Errorf("%w: tmdb api_key is required", domain.ErrInvalidArgument)
	}
	proxyCfg, err := s.settings.GetDecryptedProxyConfig(ctx)
	if err != nil {
		return domain.TMDBConfigStatus{}, err
	}
	client, err := s.tmdbClientFactory(apiKey, proxyCfg)
	if err != nil {
		return domain.TMDBConfigStatus{}, err
	}
	if err := client.Validate(ctx); err != nil {
		if apiErr, ok := tmdb.IsAPIError(err); ok && apiErr.IsUnauthorized() {
			return domain.TMDBConfigStatus{}, fmt.Errorf("%w: invalid TMDB API key", domain.ErrInvalidArgument)
		}
		return domain.TMDBConfigStatus{}, fmt.Errorf("%w: validate TMDB API key: %w", domain.ErrUpstream, err)
	}

	enc, err := s.box.EncryptString(apiKey)
	if err != nil {
		return domain.TMDBConfigStatus{}, fmt.Errorf("encrypt tmdb api key: %w", err)
	}
	cfg := storedTMDBConfig{
		EncryptedAPIKey: enc,
		UpdatedAt:       s.now().UTC().Format(time.RFC3339Nano),
	}
	if err := s.saveStoredTMDBConfig(ctx, cfg); err != nil {
		return domain.TMDBConfigStatus{}, err
	}
	return s.GetTMDBStatus(ctx)
}

// DisconnectTMDB removes the stored TMDB API key.
func (s *EmbyService) DisconnectTMDB(ctx context.Context, principal domain.Principal) error {
	if !principal.IsSession() {
		return domain.ErrForbidden
	}
	return s.saveStoredTMDBConfig(ctx, storedTMDBConfig{
		UpdatedAt: s.now().UTC().Format(time.RFC3339Nano),
	})
}

// --- Library Sync Trigger & Periodic Scheduler ---

// TriggerEmbySync enqueues a deduplicated background Emby library snapshot & matching job.
func (s *EmbyService) TriggerEmbySync(ctx context.Context, principal domain.Principal) (domain.JobInfo, error) {
	if !principal.CanWrite() {
		return domain.JobInfo{}, domain.ErrForbidden
	}
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return domain.JobInfo{}, err
	}
	if cfg.EncryptedAPIKey == "" {
		return domain.JobInfo{}, domain.ErrEmbyNotConfigured
	}
	if s.queue == nil {
		return domain.JobInfo{}, fmt.Errorf("worker queue not initialized")
	}
	job, err := s.queue.Enqueue(ctx, worker.EnqueueParams{
		Kind:      JobKindEmbySync,
		DedupeKey: "emby_sync:full",
		Payload:   map[string]any{"trigger": "manual"},
	})
	if err != nil {
		return domain.JobInfo{}, err
	}
	return toDomainJobInfo(job), nil
}

// RunPeriodicSync schedules periodic Emby library snapshot syncs until ctx is canceled.
func (s *EmbyService) RunPeriodicSync(ctx context.Context) {
	ticker := time.NewTicker(s.syncInterval)
	defer ticker.Stop()

	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			cfg, err := s.loadStoredEmbyConfig(ctx)
			if err != nil || cfg.EncryptedAPIKey == "" || s.queue == nil {
				continue
			}
			_, err = s.queue.Enqueue(ctx, worker.EnqueueParams{
				Kind:      JobKindEmbySync,
				DedupeKey: "emby_sync:full",
				Payload:   map[string]any{"trigger": "periodic"},
			})
			if err != nil {
				s.logger.Warn("failed to enqueue periodic emby sync", "err", err)
			}
		}
	}
}

// SyncLibrarySnapshot fetches the full authorized Emby snapshot into emby_items, runs 3-tier
// auto-matching (preserving source='manual' bindings), and refreshes works.media_status.
func (s *EmbyService) SyncLibrarySnapshot(ctx context.Context) (domain.EmbySyncSummary, error) {
	client, cfg, err := s.newEmbyClient(ctx)
	if err != nil {
		if errors.Is(err, domain.ErrEmbyNotConfigured) {
			_ = s.store.Writer().SetAllWorksMediaStatusUnknown(ctx, s.now().UTC().Format(time.RFC3339Nano))
		}
		return domain.EmbySyncSummary{}, err
	}

	failSync := func(syncErr error) (domain.EmbySyncSummary, error) {
		cfg.LastSyncOK = false
		cfg.LastSyncError = syncErr.Error()
		_ = s.saveStoredEmbyConfig(ctx, cfg)
		_ = s.store.Writer().SetAllWorksMediaStatusUnknown(ctx, s.now().UTC().Format(time.RFC3339Nano))
		return domain.EmbySyncSummary{}, syncErr
	}

	info, err := client.GetServerInfo(ctx)
	if err != nil {
		return failSync(err)
	}
	if cfg.ServerID != "" && info.ID != cfg.ServerID {
		return failSync(fmt.Errorf("emby server identity changed (%s -> %s)", cfg.ServerID, info.ID))
	}
	cfg.ServerID = info.ID
	cfg.ServerName = info.ServerName

	libs, err := client.ListLibraries(ctx)
	if err != nil {
		return failSync(err)
	}
	authorizedIDs, err := resolveAuthorizedLibraries(cfg.LibraryIDs, libs)
	if err != nil {
		return failSync(err)
	}

	rawItems, err := client.ListLibrarySnapshot(ctx, cfg.ServerID, authorizedIDs)
	if err != nil {
		return failSync(err)
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		for _, item := range rawItems {
			params, ok := embyItemToUpsertParams(cfg.ServerID, item, nowStr)
			if !ok {
				continue
			}
			if err := q.UpsertEmbyItem(ctx, params); err != nil {
				return err
			}
		}
		return q.DeleteStaleEmbyItems(ctx, sqlcgen.DeleteStaleEmbyItemsParams{
			ServerID: cfg.ServerID,
			SyncedAt: nowStr,
		})
	})
	if err != nil {
		return failSync(fmt.Errorf("commit emby snapshot: %w", err))
	}

	// Build optional TMDB client (errors ignored so Emby sync never fails due to optional TMDB).
	tmdbClient := s.tryNewTMDBClient(ctx)

	summary, err := s.reconcileAllWorks(ctx, cfg.ServerID, tmdbClient)
	if err != nil {
		return failSync(err)
	}
	summary.SnapshotItems = len(rawItems)

	cfg.LastSyncAt = nowStr
	cfg.LastSyncOK = true
	cfg.LastSyncError = ""
	if err := s.saveStoredEmbyConfig(ctx, cfg); err != nil {
		return domain.EmbySyncSummary{}, err
	}
	return summary, nil
}

func (s *EmbyService) handleEmbySyncJob(ctx context.Context, _ json.RawMessage) error {
	_, err := s.SyncLibrarySnapshot(ctx)
	if err == nil {
		return nil
	}
	if errors.Is(err, domain.ErrEmbyNotConfigured) {
		return &worker.PermanentError{Err: err}
	}
	if apiErr, ok := emby.IsAPIError(err); ok {
		if apiErr.IsRateLimited() {
			return &worker.RetryAfterError{Delay: apiErr.RetryAfter, Err: err}
		}
		if apiErr.IsUnauthorized() {
			return &worker.RetryAfterError{Delay: 10 * time.Minute, Err: err}
		}
	}
	return err
}

// --- Visual Manual Picker & Manual Binding APIs (L3) ---

// ListCatalogItems lists Movies and Series from the local Emby snapshot for manual picking.
func (s *EmbyService) ListCatalogItems(ctx context.Context, kindFilter, query string, limit int64) ([]domain.EmbyCatalogItem, error) {
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return nil, err
	}
	if cfg.ServerID == "" {
		return []domain.EmbyCatalogItem{}, nil
	}
	if limit <= 0 || limit > 200 {
		limit = 50
	}
	var kf *string
	if k := strings.TrimSpace(kindFilter); k != "" {
		if k != "movie" && k != "series" {
			return nil, fmt.Errorf("%w: kind must be movie or series", domain.ErrInvalidArgument)
		}
		kf = &k
	}
	var likePat *string
	if q := strings.TrimSpace(query); q != "" {
		p := "%" + q + "%"
		likePat = &p
	}

	rows, err := s.store.Reader().ListEmbyCatalogItems(ctx, sqlcgen.ListEmbyCatalogItemsParams{
		ServerID:    cfg.ServerID,
		KindFilter:  kf,
		LikePattern: likePat,
		PageLimit:   limit,
	})
	if err != nil {
		return nil, fmt.Errorf("list emby catalog: %w", err)
	}
	out := make([]domain.EmbyCatalogItem, 0, len(rows))
	for _, r := range rows {
		out = append(out, domain.EmbyCatalogItem{
			ServerID:     r.ServerID,
			ItemID:       r.ItemID,
			Kind:         r.Kind,
			Name:         r.Name,
			OriginalName: r.OriginalName,
			Year:         r.Year,
			PremiereDate: r.PremiereDate,
			TMDBID:       r.TmdbID,
			IsActual:     r.IsActual != 0,
		})
	}
	return out, nil
}

// ListSeriesSeasons returns all synced seasons of an Emby series (including Season 00 Specials).
func (s *EmbyService) ListSeriesSeasons(ctx context.Context, seriesID string) ([]domain.EmbySeasonPreview, error) {
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return nil, err
	}
	if cfg.ServerID == "" {
		return nil, domain.ErrEmbyNotConfigured
	}
	seriesID = strings.TrimSpace(seriesID)
	if seriesID == "" {
		return nil, fmt.Errorf("%w: series_id is required", domain.ErrInvalidArgument)
	}
	rows, err := s.store.Reader().ListEmbySeasonsBySeries(ctx, sqlcgen.ListEmbySeasonsBySeriesParams{
		ServerID: cfg.ServerID,
		SeriesID: &seriesID,
	})
	if err != nil {
		return nil, fmt.Errorf("list emby seasons: %w", err)
	}
	out := make([]domain.EmbySeasonPreview, 0, len(rows))
	for _, r := range rows {
		sid := ""
		if r.SeriesID != nil {
			sid = *r.SeriesID
		}
		out = append(out, domain.EmbySeasonPreview{
			ServerID:           r.ServerID,
			ItemID:             r.ItemID,
			SeriesID:           sid,
			Name:               r.Name,
			SeasonNumber:       r.SeasonNumber,
			PremiereDate:       r.PremiereDate,
			ActualEpisodeCount: r.ActualEpisodeCount,
		})
	}
	return out, nil
}

// ListSeasonEpisodes returns all synced episodes inside an Emby season for range selection preview.
func (s *EmbyService) ListSeasonEpisodes(ctx context.Context, seasonID string) ([]domain.EmbyEpisodePreview, error) {
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return nil, err
	}
	if cfg.ServerID == "" {
		return nil, domain.ErrEmbyNotConfigured
	}
	seasonID = strings.TrimSpace(seasonID)
	if seasonID == "" {
		return nil, fmt.Errorf("%w: season_id is required", domain.ErrInvalidArgument)
	}
	rows, err := s.store.Reader().ListEmbyEpisodesBySeason(ctx, sqlcgen.ListEmbyEpisodesBySeasonParams{
		ServerID: cfg.ServerID,
		ParentID: &seasonID,
	})
	if err != nil {
		return nil, fmt.Errorf("list emby episodes: %w", err)
	}
	out := make([]domain.EmbyEpisodePreview, 0, len(rows))
	for _, r := range rows {
		sid := ""
		if r.SeriesID != nil {
			sid = *r.SeriesID
		}
		pid := ""
		if r.ParentID != nil {
			pid = *r.ParentID
		}
		out = append(out, domain.EmbyEpisodePreview{
			ServerID:         r.ServerID,
			ItemID:           r.ItemID,
			SeasonID:         pid,
			SeriesID:         sid,
			Name:             r.Name,
			SeasonNumber:     r.SeasonNumber,
			EpisodeNumber:    r.EpisodeNumber,
			EpisodeNumberEnd: r.EpisodeNumberEnd,
			PremiereDate:     r.PremiereDate,
			IsActual:         r.IsActual != 0,
			UserPlayed:       r.UserPlayed != 0,
		})
	}
	return out, nil
}

// SetManualMediaBindings replaces a work's media bindings with manually confirmed bindings
// (source='manual', never overwritten by automatic Emby scans) and refreshes media_status.
func (s *EmbyService) SetManualMediaBindings(
	ctx context.Context,
	principal domain.Principal,
	workID string,
	inputs []ManualMediaBindingInput,
) ([]domain.MediaBinding, domain.MediaStatus, error) {
	if !principal.CanWrite() {
		return nil, domain.MediaUnknown, domain.ErrForbidden
	}
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return nil, domain.MediaUnknown, err
	}
	if cfg.ServerID == "" {
		return nil, domain.MediaUnknown, domain.ErrEmbyNotConfigured
	}
	if _, err := s.store.Reader().GetWorkByID(ctx, workID); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, domain.MediaUnknown, domain.ErrNotFound
		}
		return nil, domain.MediaUnknown, fmt.Errorf("get work: %w", err)
	}

	type validatedBinding struct {
		embyItem     sqlcgen.EmbyItem
		seriesTMDBID string
		kind         domain.MediaBindingKind
		epStart      *int64
		epEnd        *int64
	}

	validated := make([]validatedBinding, 0, len(inputs))
	for _, in := range inputs {
		if !in.Kind.Valid() {
			return nil, domain.MediaUnknown, fmt.Errorf("%w: invalid binding kind %q", domain.ErrInvalidArgument, in.Kind)
		}
		itemID := strings.TrimSpace(in.EmbyItemID)
		if itemID == "" {
			return nil, domain.MediaUnknown, fmt.Errorf("%w: emby_item_id is required", domain.ErrInvalidArgument)
		}
		item, err := s.store.Reader().GetEmbyItem(ctx, sqlcgen.GetEmbyItemParams{
			ServerID: cfg.ServerID,
			ItemID:   itemID,
		})
		if err != nil {
			if errors.Is(err, sql.ErrNoRows) {
				return nil, domain.MediaUnknown, fmt.Errorf("%w: emby item %q not found in local snapshot", domain.ErrNotFound, itemID)
			}
			return nil, domain.MediaUnknown, err
		}
		if item.Kind != string(in.Kind) {
			return nil, domain.MediaUnknown, fmt.Errorf("%w: emby item %q has kind %q, expected %q", domain.ErrInvalidArgument, itemID, item.Kind, in.Kind)
		}
		if in.Kind == domain.MediaBindingMovie {
			if in.EpisodeStart != nil || in.EpisodeEnd != nil {
				return nil, domain.MediaUnknown, fmt.Errorf("%w: movie bindings cannot have episode ranges", domain.ErrInvalidArgument)
			}
		} else {
			if (in.EpisodeStart == nil) != (in.EpisodeEnd == nil) {
				return nil, domain.MediaUnknown, fmt.Errorf("%w: episode_start and episode_end must both be set or both omitted", domain.ErrInvalidArgument)
			}
			if in.EpisodeStart != nil && (*in.EpisodeStart < 1 || *in.EpisodeEnd < *in.EpisodeStart) {
				return nil, domain.MediaUnknown, fmt.Errorf("%w: invalid episode range %d..%d", domain.ErrInvalidArgument, *in.EpisodeStart, *in.EpisodeEnd)
			}
		}

		tmdbID := item.TmdbID
		if in.Kind == domain.MediaBindingSeason && item.SeriesID != nil && *item.SeriesID != "" {
			if seriesItem, sErr := s.store.Reader().GetEmbyItem(ctx, sqlcgen.GetEmbyItemParams{
				ServerID: cfg.ServerID,
				ItemID:   *item.SeriesID,
			}); sErr == nil && seriesItem.TmdbID != "" {
				tmdbID = seriesItem.TmdbID
			}
		}
		validated = append(validated, validatedBinding{
			embyItem:     item,
			seriesTMDBID: tmdbID,
			kind:         in.Kind,
			epStart:      in.EpisodeStart,
			epEnd:        in.EpisodeEnd,
		})
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		if err := q.DeleteMediaBindingsByWorkID(ctx, workID); err != nil {
			return err
		}
		for _, vb := range validated {
			if _, err := q.InsertMediaBinding(ctx, sqlcgen.InsertMediaBindingParams{
				ID:           domain.NewID(domain.PrefixBinding),
				WorkID:       workID,
				ServerID:     cfg.ServerID,
				EmbyItemID:   vb.embyItem.ItemID,
				Kind:         string(vb.kind),
				TmdbID:       vb.seriesTMDBID,
				SeasonNumber: vb.embyItem.SeasonNumber,
				EpisodeStart: vb.epStart,
				EpisodeEnd:   vb.epEnd,
				Source:       string(domain.MediaBindingManual),
				ConfirmedAt:  nowStr,
			}); err != nil {
				return err
			}
		}
		return nil
	})
	if err != nil {
		return nil, domain.MediaUnknown, fmt.Errorf("save manual media bindings: %w", err)
	}

	status, err := s.refreshSingleWorkMediaStatus(ctx, cfg, workID)
	if err != nil {
		return nil, domain.MediaUnknown, err
	}
	bindings, err := s.ListWorkBindings(ctx, workID)
	if err != nil {
		return nil, domain.MediaUnknown, err
	}
	return bindings, status, nil
}

// DeleteMediaBinding removes a single binding from a work and refreshes its media_status.
func (s *EmbyService) DeleteMediaBinding(ctx context.Context, principal domain.Principal, workID, bindingID string) (domain.MediaStatus, error) {
	if !principal.CanWrite() {
		return domain.MediaUnknown, domain.ErrForbidden
	}
	affected, err := s.store.Writer().DeleteMediaBindingByID(ctx, sqlcgen.DeleteMediaBindingByIDParams{
		ID:     bindingID,
		WorkID: workID,
	})
	if err != nil {
		return domain.MediaUnknown, fmt.Errorf("delete media binding: %w", err)
	}
	if affected == 0 {
		return domain.MediaUnknown, domain.ErrNotFound
	}
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return domain.MediaUnknown, err
	}
	return s.refreshSingleWorkMediaStatus(ctx, cfg, workID)
}

// SetWorkTMDBOverride sets or clears works.tmdb_override and re-evaluates media_status if Emby is synced.
func (s *EmbyService) SetWorkTMDBOverride(ctx context.Context, principal domain.Principal, workID, rawTarget string) (domain.Work, error) {
	if !principal.CanWrite() {
		return domain.Work{}, domain.ErrForbidden
	}
	var canonical *string
	trimmed := strings.TrimSpace(rawTarget)
	if trimmed != "" {
		parsed, err := mapping.ParseTarget(trimmed)
		if err != nil {
			return domain.Work{}, fmt.Errorf("%w: %w", domain.ErrInvalidArgument, err)
		}
		v := parsed.String()
		canonical = &v
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	updated, err := s.store.Writer().UpdateWorkTMDBOverride(ctx, sqlcgen.UpdateWorkTMDBOverrideParams{
		TmdbOverride: canonical,
		UpdatedAt:    nowStr,
		ID:           workID,
	})
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.Work{}, domain.ErrNotFound
		}
		return domain.Work{}, fmt.Errorf("update tmdb override: %w", err)
	}

	if cfg, cfgErr := s.loadStoredEmbyConfig(ctx); cfgErr == nil && cfg.EncryptedAPIKey != "" && cfg.LastSyncOK && cfg.ServerID != "" {
		tmdbClient := s.tryNewTMDBClient(ctx)
		_, _ = s.reconcileAllWorks(ctx, cfg.ServerID, tmdbClient)
		if reloaded, rErr := s.store.Reader().GetWorkByID(ctx, workID); rErr == nil {
			updated = reloaded
		}
	}

	watched, _ := s.store.Reader().CountWatchedMainEpisodesByWorkID(ctx, workID)
	return workRowToDomainWork(updated, watched), nil
}

// ListWorkBindings returns enriched media bindings for a work.
func (s *EmbyService) ListWorkBindings(ctx context.Context, workID string) ([]domain.MediaBinding, error) {
	rows, err := s.store.Reader().ListMediaBindingsByWorkID(ctx, workID)
	if err != nil {
		return nil, fmt.Errorf("list work bindings: %w", err)
	}
	return enrichMediaBindings(ctx, s.store.Reader(), rows), nil
}

func enrichMediaBindings(ctx context.Context, q *sqlcgen.Queries, rows []sqlcgen.MediaBinding) []domain.MediaBinding {
	out := make([]domain.MediaBinding, 0, len(rows))
	for _, r := range rows {
		b := domain.MediaBinding{
			ID:           r.ID,
			WorkID:       r.WorkID,
			ServerID:     r.ServerID,
			EmbyItemID:   r.EmbyItemID,
			Kind:         domain.MediaBindingKind(r.Kind),
			TMDBID:       r.TmdbID,
			SeasonNumber: r.SeasonNumber,
			EpisodeStart: r.EpisodeStart,
			EpisodeEnd:   r.EpisodeEnd,
			Source:       domain.MediaBindingSource(r.Source),
			ConfirmedAt:  parseTimeOrZero(r.ConfirmedAt),
		}
		if item, err := q.GetEmbyItem(ctx, sqlcgen.GetEmbyItemParams{
			ServerID: r.ServerID,
			ItemID:   r.EmbyItemID,
		}); err == nil {
			b.EmbyName = item.Name
			if item.SeriesID != nil && *item.SeriesID != "" {
				b.EmbySeriesID = *item.SeriesID
				if series, sErr := q.GetEmbyItem(ctx, sqlcgen.GetEmbyItemParams{
					ServerID: r.ServerID,
					ItemID:   *item.SeriesID,
				}); sErr == nil {
					b.EmbySeriesName = series.Name
				}
			}
		}
		out = append(out, b)
	}
	return out
}

// --- 3-Tier Auto-Matching Engine (D7, D8, A06, A07) ---

type snapshotIndex struct {
	serverID           string
	itemsByID          map[string]sqlcgen.EmbyItem
	moviesByTMDB       map[string][]sqlcgen.EmbyItem
	seriesByTMDB       map[string][]sqlcgen.EmbyItem
	moviesByNormName   map[string][]sqlcgen.EmbyItem
	seriesByNormName   map[string][]sqlcgen.EmbyItem
	seasonsBySeriesID  map[string][]sqlcgen.EmbyItem
	episodesBySeasonID map[string][]sqlcgen.EmbyItem
}

func buildSnapshotIndex(serverID string, rows []sqlcgen.EmbyItem) *snapshotIndex {
	idx := &snapshotIndex{
		serverID:           serverID,
		itemsByID:          make(map[string]sqlcgen.EmbyItem, len(rows)),
		moviesByTMDB:       make(map[string][]sqlcgen.EmbyItem),
		seriesByTMDB:       make(map[string][]sqlcgen.EmbyItem),
		moviesByNormName:   make(map[string][]sqlcgen.EmbyItem),
		seriesByNormName:   make(map[string][]sqlcgen.EmbyItem),
		seasonsBySeriesID:  make(map[string][]sqlcgen.EmbyItem),
		episodesBySeasonID: make(map[string][]sqlcgen.EmbyItem),
	}

	addByName := func(m map[string][]sqlcgen.EmbyItem, item sqlcgen.EmbyItem) {
		seen := make(map[string]struct{}, 2)
		for _, raw := range []string{item.Name, item.OriginalName} {
			normName := normalizeTitle(raw)
			if normName == "" {
				continue
			}
			if _, ok := seen[normName]; ok {
				continue
			}
			seen[normName] = struct{}{}
			m[normName] = append(m[normName], item)
		}
	}

	for _, r := range rows {
		idx.itemsByID[r.ItemID] = r
		switch r.Kind {
		case "movie":
			if r.TmdbID != "" {
				idx.moviesByTMDB[r.TmdbID] = append(idx.moviesByTMDB[r.TmdbID], r)
			}
			addByName(idx.moviesByNormName, r)
		case "series":
			if r.TmdbID != "" {
				idx.seriesByTMDB[r.TmdbID] = append(idx.seriesByTMDB[r.TmdbID], r)
			}
			addByName(idx.seriesByNormName, r)
		case "season":
			sid := ""
			if r.SeriesID != nil && *r.SeriesID != "" {
				sid = *r.SeriesID
			} else if r.ParentID != nil {
				sid = *r.ParentID
			}
			if sid != "" {
				idx.seasonsBySeriesID[sid] = append(idx.seasonsBySeriesID[sid], r)
			}
		case "episode":
			pid := ""
			if r.ParentID != nil {
				pid = *r.ParentID
			}
			if pid != "" {
				idx.episodesBySeasonID[pid] = append(idx.episodesBySeasonID[pid], r)
			}
		}
	}
	return idx
}

func (idx *snapshotIndex) bindingHasActualMedia(b sqlcgen.MediaBinding) bool {
	if b.ServerID != idx.serverID {
		return false
	}
	switch b.Kind {
	case "movie":
		item, ok := idx.itemsByID[b.EmbyItemID]
		return ok && item.Kind == "movie" && item.IsActual != 0
	case "season":
		eps := idx.episodesBySeasonID[b.EmbyItemID]
		for _, ep := range eps {
			if ep.IsActual == 0 {
				continue
			}
			if b.EpisodeStart == nil || b.EpisodeEnd == nil {
				return true
			}
			if ep.EpisodeNumber == nil {
				continue
			}
			epStart := *ep.EpisodeNumber
			epEnd := epStart
			if ep.EpisodeNumberEnd != nil && *ep.EpisodeNumberEnd > epEnd {
				epEnd = *ep.EpisodeNumberEnd
			}
			if maxInt64(epStart, *b.EpisodeStart) <= minInt64(epEnd, *b.EpisodeEnd) {
				return true
			}
		}
		return false
	default:
		return false
	}
}

type autoMatchProposal struct {
	workID       string
	tmdbResolved *string
	mediaStatus  domain.MediaStatus
	binding      *proposedBinding
	keepManual   bool
}

type proposedBinding struct {
	embyItemID   string
	kind         domain.MediaBindingKind
	tmdbID       string
	seasonNumber *int64
	episodeStart *int64
	episodeEnd   *int64
}

func (s *EmbyService) reconcileAllWorks(ctx context.Context, serverID string, tmdbClient TMDBClient) (domain.EmbySyncSummary, error) {
	items, err := s.store.Reader().ListEmbyItemsByServer(ctx, serverID)
	if err != nil {
		return domain.EmbySyncSummary{}, fmt.Errorf("list emby snapshot: %w", err)
	}
	idx := buildSnapshotIndex(serverID, items)

	works, err := s.store.Reader().ListAllCollectedWorks(ctx)
	if err != nil {
		return domain.EmbySyncSummary{}, fmt.Errorf("list collected works: %w", err)
	}

	allBindings, err := s.store.Reader().ListMediaBindingsByServer(ctx, serverID)
	if err != nil {
		return domain.EmbySyncSummary{}, fmt.Errorf("list existing bindings: %w", err)
	}
	manualByWork := make(map[string][]sqlcgen.MediaBinding)
	manualBySeason := make(map[string][]sqlcgen.MediaBinding)
	for _, b := range allBindings {
		if b.Source == string(domain.MediaBindingManual) {
			manualByWork[b.WorkID] = append(manualByWork[b.WorkID], b)
			if b.Kind == string(domain.MediaBindingSeason) {
				manualBySeason[b.EmbyItemID] = append(manualBySeason[b.EmbyItemID], b)
			}
		}
	}

	proposals := make([]autoMatchProposal, 0, len(works))
	tmdbSearchCache := make(map[string]tmdb.SearchPage)

	for _, w := range works {
		// Rule 0: Manual bindings are NEVER overwritten by auto-matching.
		if manuals := manualByWork[w.ID]; len(manuals) > 0 {
			status := domain.MediaMissing
			for _, b := range manuals {
				if idx.bindingHasActualMedia(b) {
					status = domain.MediaInLibrary
					break
				}
			}
			proposals = append(proposals, autoMatchProposal{
				workID:       w.ID,
				tmdbResolved: w.TmdbResolved,
				mediaStatus:  status,
				keepManual:   true,
			})
			continue
		}

		epRows, err := s.store.Reader().ListEpisodesByWorkID(ctx, w.ID)
		if err != nil {
			return domain.EmbySyncSummary{}, fmt.Errorf("list episodes for work %s: %w", w.ID, err)
		}

		proposal := s.matchSingleWork(ctx, w, epRows, idx, manualBySeason, tmdbClient, tmdbSearchCache)
		proposals = append(proposals, proposal)
	}

	// Detect collisions between two different works' auto-proposed ranges on the same season.
	resolveAutoProposalCollisions(proposals)

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	summary := domain.EmbySyncSummary{
		ServerID:       serverID,
		WorksEvaluated: len(proposals),
	}

	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		for _, p := range proposals {
			if p.keepManual {
				summary.ManualPreserved++
			} else {
				if err := q.DeleteAutoMediaBindingsByWorkID(ctx, p.workID); err != nil {
					return err
				}
				if p.binding != nil {
					if _, err := q.InsertMediaBinding(ctx, sqlcgen.InsertMediaBindingParams{
						ID:           domain.NewID(domain.PrefixBinding),
						WorkID:       p.workID,
						ServerID:     serverID,
						EmbyItemID:   p.binding.embyItemID,
						Kind:         string(p.binding.kind),
						TmdbID:       p.binding.tmdbID,
						SeasonNumber: p.binding.seasonNumber,
						EpisodeStart: p.binding.episodeStart,
						EpisodeEnd:   p.binding.episodeEnd,
						Source:       string(domain.MediaBindingAuto),
						ConfirmedAt:  nowStr,
					}); err != nil {
						return err
					}
					summary.AutoBindingsSaved++
				}
			}

			if err := q.UpdateWorkMediaInfo(ctx, sqlcgen.UpdateWorkMediaInfoParams{
				TmdbResolved: p.tmdbResolved,
				MediaStatus:  string(p.mediaStatus),
				UpdatedAt:    nowStr,
				ID:           p.workID,
			}); err != nil {
				return err
			}

			switch p.mediaStatus {
			case domain.MediaInLibrary:
				summary.WorksInLibrary++
			case domain.MediaMissing:
				summary.WorksMissing++
			case domain.MediaAmbiguous:
				summary.WorksAmbiguous++
			}
		}
		return nil
	})
	if err != nil {
		return domain.EmbySyncSummary{}, fmt.Errorf("commit emby matching results: %w", err)
	}
	return summary, nil
}

func (s *EmbyService) matchSingleWork(
	ctx context.Context,
	w sqlcgen.Work,
	epRows []sqlcgen.Episode,
	idx *snapshotIndex,
	manualBySeason map[string][]sqlcgen.MediaBinding,
	tmdbClient TMDBClient,
	tmdbCache map[string]tmdb.SearchPage,
) autoMatchProposal {
	resolvedPtr := w.TmdbResolved

	// --- Tier 1: TMDB Override -> Built-in Mapping -> Cached Resolved ---
	var target mapping.Target
	hasTarget := false

	if w.TmdbOverride != nil && *w.TmdbOverride != "" {
		if parsed, err := mapping.ParseTarget(*w.TmdbOverride); err == nil {
			target = parsed
			hasTarget = true
		}
	}
	if !hasTarget && s.mappingTable != nil {
		if mapped, ok := s.mappingTable.Lookup(w.BangumiSubjectID); ok {
			target = mapped
			hasTarget = true
			v := mapped.String()
			resolvedPtr = &v
		}
	}
	if !hasTarget && w.TmdbResolved != nil && *w.TmdbResolved != "" {
		if parsed, err := mapping.ParseTarget(*w.TmdbResolved); err == nil {
			target = parsed
			hasTarget = true
		}
	}

	// --- Tier 2a: Optional TMDB v3 API Lookup ---
	if !hasTarget && tmdbClient != nil {
		if looked, ok := lookupTMDBViaAPI(ctx, tmdbClient, w, tmdbCache); ok {
			target = looked
			hasTarget = true
			v := looked.String()
			resolvedPtr = &v
		}
	}

	// If we have a TMDB target, match against Emby snapshot by TMDB ID first.
	if hasTarget {
		switch target.Kind {
		case "movie":
			movies := filterActualItems(idx.moviesByTMDB[target.ID])
			switch len(movies) {
			case 0:
				return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaMissing}
			case 1:
				return autoMatchProposal{
					workID:       w.ID,
					tmdbResolved: resolvedPtr,
					mediaStatus:  domain.MediaInLibrary,
					binding: &proposedBinding{
						embyItemID: movies[0].ItemID,
						kind:       domain.MediaBindingMovie,
						tmdbID:     target.ID,
					},
				}
			default:
				return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaAmbiguous}
			}

		case "tv":
			seriesList := idx.seriesByTMDB[target.ID]
			switch len(seriesList) {
			case 0:
				return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaMissing}
			case 1:
				return matchWorkToSeries(w, epRows, seriesList[0], target.Season, idx, manualBySeason, resolvedPtr)
			default:
				return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaAmbiguous}
			}
		}
	}

	// --- Tier 2b: Title Normalization & Season Suffix Stripping Fallback ---
	names := candidateSearchNames(w.NameCn, w.Name)
	matchedSeries := make(map[string]sqlcgen.EmbyItem)
	matchedMovies := make(map[string]sqlcgen.EmbyItem)

	for _, name := range names {
		normName := normalizeTitle(name)
		if normName == "" {
			continue
		}
		for _, ser := range idx.seriesByNormName[normName] {
			matchedSeries[ser.ItemID] = ser
		}
		for _, mv := range idx.moviesByNormName[normName] {
			if mv.IsActual != 0 {
				matchedMovies[mv.ItemID] = mv
			}
		}
	}

	totalCandidates := len(matchedSeries) + len(matchedMovies)
	if totalCandidates == 0 {
		return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaMissing}
	}

	// Prefer movie when work has <=1 episodes and only movies matched; prefer series when >1 episodes and only series matched.
	if len(matchedSeries) == 1 && len(matchedMovies) == 0 {
		for _, ser := range matchedSeries {
			return matchWorkToSeries(w, epRows, ser, nil, idx, manualBySeason, resolvedPtr)
		}
	}
	if len(matchedMovies) == 1 && len(matchedSeries) == 0 {
		for _, mv := range matchedMovies {
			if movieMatchesWorkDate(w.AirDate, mv.PremiereDate, mv.Year) {
				return autoMatchProposal{
					workID:       w.ID,
					tmdbResolved: resolvedPtr,
					mediaStatus:  domain.MediaInLibrary,
					binding: &proposedBinding{
						embyItemID: mv.ItemID,
						kind:       domain.MediaBindingMovie,
						tmdbID:     mv.TmdbID,
					},
				}
			}
			return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaMissing}
		}
	}

	// If both movie and series matched by name, disambiguate if work has >= 2 episodes (clearly TV) and 1 series.
	if len(matchedSeries) == 1 && w.TotalEpisodes >= 2 {
		for _, ser := range matchedSeries {
			return matchWorkToSeries(w, epRows, ser, nil, idx, manualBySeason, resolvedPtr)
		}
	}
	return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaAmbiguous}
}

type seasonCandidate struct {
	season         sqlcgen.EmbyItem
	start          *int64
	end            *int64
	matchedCount   int
	contradicted   int
	totalAbsDays   int
	hasActualMedia bool
}

// matchWorkToSeries runs ±14-day majority episode anchor voting across a series' seasons
// to bind either a full season or a split-cour range (episode_start..episode_end).
func matchWorkToSeries(
	w sqlcgen.Work,
	epRows []sqlcgen.Episode,
	series sqlcgen.EmbyItem,
	forcedSeason *int,
	idx *snapshotIndex,
	manualBySeason map[string][]sqlcgen.MediaBinding,
	resolvedPtr *string,
) autoMatchProposal {
	seasons := idx.seasonsBySeriesID[series.ItemID]
	if len(seasons) == 0 {
		return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaMissing}
	}

	// Extract sorted main episodes (ep_type == 0) with valid positive integer sorts.
	mainEps := make([]sqlcgen.Episode, 0, len(epRows))
	for _, ep := range epRows {
		if ep.EpType == 0 && ep.Sort >= 1 && math.Trunc(ep.Sort) == ep.Sort {
			mainEps = append(mainEps, ep)
		}
	}
	sort.Slice(mainEps, func(i, j int) bool { return mainEps[i].Sort < mainEps[j].Sort })

	candidates := make([]seasonCandidate, 0, len(seasons))

	for _, season := range seasons {
		if forcedSeason != nil {
			if season.SeasonNumber == nil || int(*season.SeasonNumber) != *forcedSeason {
				continue
			}
		} else if season.SeasonNumber != nil && *season.SeasonNumber == 0 {
			// Season 00 (Specials) is excluded from automatic matching unless explicitly targeted via tmdb_override or manual binding.
			continue
		}

		actualEps := filterActualSeasonEpisodes(idx.episodesBySeasonID[season.ItemID])
		if len(actualEps) == 0 {
			continue
		}

		if len(mainEps) > 0 {
			if cand, ok := voteSeasonWithEpisodes(season, mainEps, actualEps); ok {
				candidates = append(candidates, cand)
			}
		} else if cand, ok := matchSeasonByWorkAirDate(season, w, actualEps, len(seasons) == 1); ok {
			candidates = append(candidates, cand)
		}
	}

	if len(candidates) == 0 {
		// Fallback when forcedSeason is explicitly specified and has actual media even without dates.
		if forcedSeason != nil {
			for _, season := range seasons {
				if season.SeasonNumber != nil && int(*season.SeasonNumber) == *forcedSeason {
					actualEps := filterActualSeasonEpisodes(idx.episodesBySeasonID[season.ItemID])
					if len(actualEps) > 0 {
						b := &proposedBinding{
							embyItemID:   season.ItemID,
							kind:         domain.MediaBindingSeason,
							tmdbID:       series.TmdbID,
							seasonNumber: season.SeasonNumber,
						}
						if overlapsManualBindings(b, manualBySeason[season.ItemID]) {
							return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaAmbiguous}
						}
						return autoMatchProposal{
							workID:       w.ID,
							tmdbResolved: resolvedPtr,
							mediaStatus:  domain.MediaInLibrary,
							binding:      b,
						}
					}
				}
			}
		}
		return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaMissing}
	}

	// Sort candidates: highest matchedCount, lowest contradicted, lowest totalAbsDays.
	sort.Slice(candidates, func(i, j int) bool {
		if candidates[i].matchedCount != candidates[j].matchedCount {
			return candidates[i].matchedCount > candidates[j].matchedCount
		}
		if candidates[i].contradicted != candidates[j].contradicted {
			return candidates[i].contradicted < candidates[j].contradicted
		}
		return candidates[i].totalAbsDays < candidates[j].totalAbsDays
	})

	// Check for genuine ambiguity between top two candidates.
	if len(candidates) >= 2 {
		best, second := candidates[0], candidates[1]
		if best.matchedCount == second.matchedCount &&
			best.contradicted == second.contradicted &&
			best.totalAbsDays == second.totalAbsDays {
			return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaAmbiguous}
		}
	}

	best := candidates[0]
	b := &proposedBinding{
		embyItemID:   best.season.ItemID,
		kind:         domain.MediaBindingSeason,
		tmdbID:       series.TmdbID,
		seasonNumber: best.season.SeasonNumber,
		episodeStart: best.start,
		episodeEnd:   best.end,
	}

	if overlapsManualBindings(b, manualBySeason[best.season.ItemID]) {
		return autoMatchProposal{workID: w.ID, tmdbResolved: resolvedPtr, mediaStatus: domain.MediaAmbiguous}
	}

	return autoMatchProposal{
		workID:       w.ID,
		tmdbResolved: resolvedPtr,
		mediaStatus:  domain.MediaInLibrary,
		binding:      b,
	}
}

// voteSeasonWithEpisodes implements ±14-day majority episode anchor voting between a work's
// sorted Bangumi main episodes and a single Emby season's actual episodes.
func voteSeasonWithEpisodes(season sqlcgen.EmbyItem, mainEps []sqlcgen.Episode, actualEps []sqlcgen.EmbyItem) (seasonCandidate, bool) {
	// Index actual Emby episodes by episode number (handling merged ranges).
	epByNum := make(map[int64]sqlcgen.EmbyItem, len(actualEps))
	for _, ep := range actualEps {
		if ep.EpisodeNumber == nil || *ep.EpisodeNumber < 1 {
			continue
		}
		startNum := *ep.EpisodeNumber
		endNum := startNum
		if ep.EpisodeNumberEnd != nil && *ep.EpisodeNumberEnd > endNum {
			endNum = *ep.EpisodeNumberEnd
		}
		for n := startNum; n <= endNum; n++ {
			if _, exists := epByNum[n]; !exists {
				epByNum[n] = ep
			}
		}
	}

	// Collect candidate start offsets by letting each dated Bangumi episode vote for its closest Emby episode within ±14 days.
	candidateOffsets := make(map[int64]struct{})
	for i, bgmEp := range mainEps {
		bgmDate, ok := parseISODate(bgmEp.AirDate)
		if !ok {
			continue
		}
		bestDiff := anchorToleranceDays + 1
		var bestNums []int64
		for _, embyEp := range actualEps {
			if embyEp.EpisodeNumber == nil || *embyEp.EpisodeNumber < 1 {
				continue
			}
			embyDate, ok := parseISODate(embyEp.PremiereDate)
			if !ok {
				continue
			}
			diff := absDays(bgmDate, embyDate)
			if diff > anchorToleranceDays {
				continue
			}
			if diff < bestDiff {
				bestDiff = diff
				bestNums = []int64{*embyEp.EpisodeNumber}
			} else if diff == bestDiff {
				bestNums = append(bestNums, *embyEp.EpisodeNumber)
			}
		}
		for _, num := range bestNums {
			offset := num - int64(i)
			if offset >= 1 {
				candidateOffsets[offset] = struct{}{}
			}
		}
	}

	if len(candidateOffsets) == 0 {
		return seasonCandidate{}, false
	}

	var bestCand seasonCandidate
	hasBest := false
	tie := false

	for offset := range candidateOffsets {
		start := offset
		end := offset + int64(len(mainEps)) - 1

		matched := 0
		contradicted := 0
		totalAbsDays := 0
		actualInRange := 0

		for i, bgmEp := range mainEps {
			embyNum := start + int64(i)
			embyEp, present := epByNum[embyNum]
			if !present {
				continue
			}
			actualInRange++
			bgmDate, okB := parseISODate(bgmEp.AirDate)
			embyDate, okE := parseISODate(embyEp.PremiereDate)
			if !okB || !okE {
				continue
			}
			diff := absDays(bgmDate, embyDate)
			if diff <= anchorToleranceDays {
				matched++
				totalAbsDays += diff
			} else {
				contradicted++
			}
		}

		if actualInRange == 0 || matched == 0 {
			continue
		}
		datedPairs := matched + contradicted
		// Strict majority agreement among dated overlapping episodes.
		if datedPairs >= 2 && matched*2 <= datedPairs {
			continue
		}
		if contradicted >= matched {
			continue
		}

		sVal, eVal := start, end
		cand := seasonCandidate{
			season:         season,
			start:          &sVal,
			end:            &eVal,
			matchedCount:   matched,
			contradicted:   contradicted,
			totalAbsDays:   totalAbsDays,
			hasActualMedia: true,
		}

		if !hasBest {
			bestCand = cand
			hasBest = true
			tie = false
			continue
		}
		cmp := compareSeasonCandidates(cand, bestCand)
		if cmp > 0 {
			bestCand = cand
			tie = false
		} else if cmp == 0 {
			tie = true
		}
	}

	if !hasBest || tie {
		return seasonCandidate{}, false
	}
	return bestCand, true
}

func compareSeasonCandidates(a, b seasonCandidate) int {
	if a.matchedCount != b.matchedCount {
		if a.matchedCount > b.matchedCount {
			return 1
		}
		return -1
	}
	if a.contradicted != b.contradicted {
		if a.contradicted < b.contradicted {
			return 1
		}
		return -1
	}
	if a.totalAbsDays != b.totalAbsDays {
		if a.totalAbsDays < b.totalAbsDays {
			return 1
		}
		return -1
	}
	return 0
}

// matchSeasonByWorkAirDate matches a work whose Bangumi episodes haven't been fetched yet
// by anchoring work.AirDate within ±14 days against an actual Emby episode in the season.
func matchSeasonByWorkAirDate(season sqlcgen.EmbyItem, w sqlcgen.Work, actualEps []sqlcgen.EmbyItem, onlySeason bool) (seasonCandidate, bool) {
	workDate, ok := parseISODate(w.AirDate)
	if !ok {
		// If neither work nor season has dates, only bind if this is the sole season of a TMDB-matched series.
		if onlySeason && w.TotalEpisodes > 0 {
			start := int64(1)
			end := w.TotalEpisodes
			return seasonCandidate{
				season:         season,
				start:          &start,
				end:            &end,
				matchedCount:   1,
				hasActualMedia: true,
			}, true
		}
		return seasonCandidate{}, false
	}

	bestDiff := anchorToleranceDays + 1
	var bestStart int64
	tie := false

	for _, ep := range actualEps {
		if ep.EpisodeNumber == nil || *ep.EpisodeNumber < 1 {
			continue
		}
		epDate, ok := parseISODate(ep.PremiereDate)
		if !ok {
			continue
		}
		diff := absDays(workDate, epDate)
		if diff > anchorToleranceDays {
			continue
		}
		if diff < bestDiff {
			bestDiff = diff
			bestStart = *ep.EpisodeNumber
			tie = false
		} else if diff == bestDiff && *ep.EpisodeNumber != bestStart {
			tie = true
		}
	}

	if bestStart == 0 || tie {
		return seasonCandidate{}, false
	}

	var startPtr, endPtr *int64
	if w.TotalEpisodes > 0 {
		sVal := bestStart
		eVal := bestStart + w.TotalEpisodes - 1
		startPtr = &sVal
		endPtr = &eVal
	} else if bestStart > 1 {
		sVal := bestStart
		maxEp := bestStart
		for _, ep := range actualEps {
			if ep.EpisodeNumber != nil && *ep.EpisodeNumber > maxEp {
				maxEp = *ep.EpisodeNumber
			}
		}
		startPtr = &sVal
		endPtr = &maxEp
	}

	return seasonCandidate{
		season:         season,
		start:          startPtr,
		end:            endPtr,
		matchedCount:   1,
		totalAbsDays:   bestDiff,
		hasActualMedia: true,
	}, true
}

func resolveAutoProposalCollisions(proposals []autoMatchProposal) {
	// Track auto bindings per season emby_item_id.
	type slot struct {
		idx int
		b   *proposedBinding
	}
	bySeason := make(map[string][]slot)
	for i := range proposals {
		p := &proposals[i]
		if p.keepManual || p.binding == nil || p.binding.kind != domain.MediaBindingSeason {
			continue
		}
		bySeason[p.binding.embyItemID] = append(bySeason[p.binding.embyItemID], slot{idx: i, b: p.binding})
	}

	for _, slots := range bySeason {
		if len(slots) < 2 {
			continue
		}
		collided := make(map[int]bool)
		for i := 0; i < len(slots); i++ {
			for j := i + 1; j < len(slots); j++ {
				if episodeRangesOverlap(slots[i].b.episodeStart, slots[i].b.episodeEnd, slots[j].b.episodeStart, slots[j].b.episodeEnd) {
					collided[slots[i].idx] = true
					collided[slots[j].idx] = true
				}
			}
		}
		for idx := range collided {
			proposals[idx].binding = nil
			proposals[idx].mediaStatus = domain.MediaAmbiguous
		}
	}
}

func overlapsManualBindings(proposed *proposedBinding, manuals []sqlcgen.MediaBinding) bool {
	if proposed == nil || proposed.kind != domain.MediaBindingSeason {
		return false
	}
	for _, m := range manuals {
		if episodeRangesOverlap(proposed.episodeStart, proposed.episodeEnd, m.EpisodeStart, m.EpisodeEnd) {
			return true
		}
	}
	return false
}

func episodeRangesOverlap(aStart, aEnd, bStart, bEnd *int64) bool {
	if aStart == nil || aEnd == nil || bStart == nil || bEnd == nil {
		return true
	}
	return maxInt64(*aStart, *bStart) <= minInt64(*aEnd, *bEnd)
}

func lookupTMDBViaAPI(ctx context.Context, client TMDBClient, w sqlcgen.Work, cache map[string]tmdb.SearchPage) (mapping.Target, bool) {
	names := candidateSearchNames(w.NameCn, w.Name)
	if len(names) == 0 {
		return mapping.Target{}, false
	}
	normSet := make(map[string]struct{}, len(names))
	for _, n := range names {
		if nn := normalizeTitle(n); nn != "" {
			normSet[nn] = struct{}{}
		}
	}

	candidates := make(map[string]tmdb.SearchResult)
	for _, q := range names {
		page, cached := cache[q]
		if !cached {
			var err error
			page, err = client.SearchMulti(ctx, q)
			if err != nil {
				continue
			}
			cache[q] = page
		}
		for _, res := range page.Results {
			if _, ok1 := normSet[normalizeTitle(res.Title)]; !ok1 {
				if _, ok2 := normSet[normalizeTitle(res.OriginalTitle)]; !ok2 {
					continue
				}
			}
			key := fmt.Sprintf("%s/%d", res.MediaType, res.ID)
			candidates[key] = res
		}
	}

	if len(candidates) == 0 {
		return mapping.Target{}, false
	}

	// Prefer exact or ±14-day air date match; if single exact title candidate and no air date mismatch, accept.
	workDate, hasWorkDate := parseISODate(w.AirDate)
	var dateMatches []string
	for key, res := range candidates {
		resDate, hasResDate := parseISODate(res.Date)
		if hasWorkDate && hasResDate && absDays(workDate, resDate) <= anchorToleranceDays {
			dateMatches = append(dateMatches, key)
		}
	}
	if len(dateMatches) == 1 {
		parsed, err := mapping.ParseTarget(dateMatches[0])
		if err == nil {
			return parsed, true
		}
	}
	if len(candidates) == 1 && !hasWorkDate {
		for key := range candidates {
			if parsed, err := mapping.ParseTarget(key); err == nil {
				return parsed, true
			}
		}
	}
	return mapping.Target{}, false
}

func (s *EmbyService) refreshSingleWorkMediaStatus(ctx context.Context, cfg storedEmbyConfig, workID string) (domain.MediaStatus, error) {
	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	work, err := s.store.Reader().GetWorkByID(ctx, workID)
	if err != nil {
		return domain.MediaUnknown, err
	}

	status := domain.MediaUnknown
	if cfg.EncryptedAPIKey != "" && cfg.LastSyncOK && cfg.ServerID != "" {
		items, err := s.store.Reader().ListEmbyItemsByServer(ctx, cfg.ServerID)
		if err != nil {
			return domain.MediaUnknown, err
		}
		idx := buildSnapshotIndex(cfg.ServerID, items)
		bindings, err := s.store.Reader().ListMediaBindingsByWorkID(ctx, workID)
		if err != nil {
			return domain.MediaUnknown, err
		}
		status = domain.MediaMissing
		for _, b := range bindings {
			if idx.bindingHasActualMedia(b) {
				status = domain.MediaInLibrary
				break
			}
		}
	}

	if err := s.store.Writer().UpdateWorkMediaInfo(ctx, sqlcgen.UpdateWorkMediaInfoParams{
		TmdbResolved: work.TmdbResolved,
		MediaStatus:  string(status),
		UpdatedAt:    nowStr,
		ID:           workID,
	}); err != nil {
		return domain.MediaUnknown, err
	}
	return status, nil
}

// --- Title Normalization & Suffix Stripping (Universal, Zero Per-Title Rules) ---

var seasonSuffixRe = regexp.MustCompile(`(?i)\s*[（(]?\s*(?:第[一二三四五六七八九十百0-9]+[季期部]|(?:the\s+)?final\s+season|(?:season|part)\s*[.．]?\s*(?:[0-9]+|[IVX]+)|[0-9]+(?:st|nd|rd|th)\s+season|最[终終][季章]|完[结結][篇編]|[前后後上下][篇編])\s*[）)]?\s*$`)

func normalizeTitle(raw string) string {
	nfkc := norm.NFKC.String(raw)
	var b strings.Builder
	b.Grow(len(nfkc))
	for _, r := range strings.ToLower(nfkc) {
		if unicode.IsSpace(r) || unicode.IsPunct(r) || unicode.IsSymbol(r) {
			continue
		}
		b.WriteRune(r)
	}
	return b.String()
}

func candidateSearchNames(rawNames ...string) []string {
	var out []string
	seen := make(map[string]struct{})
	add := func(s string) {
		s = strings.TrimSpace(s)
		if s == "" {
			return
		}
		if len(s) > 200 {
			s = s[:200]
		}
		if _, ok := seen[s]; !ok {
			seen[s] = struct{}{}
			out = append(out, s)
		}
	}

	for _, n := range rawNames {
		add(n)
	}
	initial := append([]string(nil), out...)
	for _, name := range initial {
		cur := name
		for {
			stripped := strings.TrimSpace(seasonSuffixRe.ReplaceAllString(cur, ""))
			if stripped == "" || stripped == cur {
				break
			}
			add(stripped)
			cur = stripped
		}
	}
	return out
}

// --- Helpers ---

func (s *EmbyService) newEmbyClient(ctx context.Context) (EmbyClient, storedEmbyConfig, error) {
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return nil, storedEmbyConfig{}, err
	}
	if cfg.EncryptedAPIKey == "" || cfg.BaseURL == "" {
		return nil, cfg, domain.ErrEmbyNotConfigured
	}
	plainKey, err := s.box.DecryptString(cfg.EncryptedAPIKey)
	if err != nil {
		return nil, cfg, fmt.Errorf("decrypt emby api key: %w", err)
	}
	client, err := s.embyClientFactory(cfg.BaseURL, plainKey)
	if err != nil {
		return nil, cfg, err
	}
	return client, cfg, nil
}

func (s *EmbyService) tryNewTMDBClient(ctx context.Context) TMDBClient {
	cfg, err := s.loadStoredTMDBConfig(ctx)
	if err != nil || cfg.EncryptedAPIKey == "" {
		return nil
	}
	plainKey, err := s.box.DecryptString(cfg.EncryptedAPIKey)
	if err != nil || plainKey == "" {
		return nil
	}
	proxyCfg, err := s.settings.GetDecryptedProxyConfig(ctx)
	if err != nil {
		return nil
	}
	client, err := s.tmdbClientFactory(plainKey, proxyCfg)
	if err != nil {
		return nil
	}
	return client
}

func (s *EmbyService) loadStoredEmbyConfig(ctx context.Context) (storedEmbyConfig, error) {
	row, err := s.store.Reader().GetSetting(ctx, settingKeyEmbyConfig)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return storedEmbyConfig{WatchPollMinutes: defaultWatchPollMinutes}, nil
		}
		return storedEmbyConfig{}, fmt.Errorf("get emby config: %w", err)
	}
	var cfg storedEmbyConfig
	if err := json.Unmarshal([]byte(row.ValueJson), &cfg); err != nil {
		return storedEmbyConfig{}, fmt.Errorf("decode emby config: %w", err)
	}
	if cfg.WatchPollMinutes <= 0 {
		cfg.WatchPollMinutes = defaultWatchPollMinutes
	}
	return cfg, nil
}

func (s *EmbyService) saveStoredEmbyConfig(ctx context.Context, cfg storedEmbyConfig) error {
	raw, err := json.Marshal(cfg)
	if err != nil {
		return fmt.Errorf("marshal emby config: %w", err)
	}
	return s.store.Writer().UpsertSetting(ctx, sqlcgen.UpsertSettingParams{
		Key:       settingKeyEmbyConfig,
		ValueJson: string(raw),
		UpdatedAt: s.now().UTC().Format(time.RFC3339Nano),
	})
}

func (s *EmbyService) loadStoredTMDBConfig(ctx context.Context) (storedTMDBConfig, error) {
	row, err := s.store.Reader().GetSetting(ctx, settingKeyTMDBConfig)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return storedTMDBConfig{}, nil
		}
		return storedTMDBConfig{}, fmt.Errorf("get tmdb config: %w", err)
	}
	var cfg storedTMDBConfig
	if err := json.Unmarshal([]byte(row.ValueJson), &cfg); err != nil {
		return storedTMDBConfig{}, fmt.Errorf("decode tmdb config: %w", err)
	}
	return cfg, nil
}

func (s *EmbyService) saveStoredTMDBConfig(ctx context.Context, cfg storedTMDBConfig) error {
	raw, err := json.Marshal(cfg)
	if err != nil {
		return fmt.Errorf("marshal tmdb config: %w", err)
	}
	return s.store.Writer().UpsertSetting(ctx, sqlcgen.UpsertSettingParams{
		Key:       settingKeyTMDBConfig,
		ValueJson: string(raw),
		UpdatedAt: s.now().UTC().Format(time.RFC3339Nano),
	})
}

func toEmbyConfigStatus(cfg storedEmbyConfig, oneTimeWebhookSecret string) domain.EmbyConfigStatus {
	libs := cfg.LibraryIDs
	if libs == nil {
		libs = []string{}
	}
	pollMinutes := cfg.WatchPollMinutes
	if pollMinutes <= 0 {
		pollMinutes = defaultWatchPollMinutes
	}
	st := domain.EmbyConfigStatus{
		Connected:          cfg.EncryptedAPIKey != "" && cfg.ServerID != "",
		BaseURL:            cfg.BaseURL,
		ServerID:           cfg.ServerID,
		ServerName:         cfg.ServerName,
		LibraryIDs:         libs,
		WatchSyncEnabled:   cfg.WatchSyncEnabled,
		WatchUserID:        cfg.WatchUserID,
		WatchUserName:      cfg.WatchUserName,
		WatchBaselineDone:  cfg.WatchBaselineDone,
		WatchPollMinutes:   pollMinutes,
		HasWebhookSecret:   cfg.EncryptedWebhookSec != "",
		WebhookPath:        embyWebhookPath,
		WebhookSecret:      oneTimeWebhookSecret,
		LastSyncOK:         cfg.LastSyncOK,
		LastSyncError:      cfg.LastSyncError,
		LastWatchPollError: cfg.LastWatchPollError,
	}
	if cfg.LastSyncAt != "" {
		if t, err := time.Parse(time.RFC3339Nano, cfg.LastSyncAt); err == nil {
			u := t.UTC()
			st.LastSyncAt = &u
		}
	}
	if cfg.LastWatchPollAt != "" {
		if t, err := time.Parse(time.RFC3339Nano, cfg.LastWatchPollAt); err == nil {
			u := t.UTC()
			st.LastWatchPollAt = &u
		}
	}
	return st
}

func resolveAuthorizedLibraries(whitelist []string, available []emby.LibraryFolder) ([]string, error) {
	availSet := make(map[string]struct{}, len(available))
	allIDs := make([]string, 0, len(available))
	for _, f := range available {
		availSet[f.ID] = struct{}{}
		allIDs = append(allIDs, f.ID)
	}
	if len(whitelist) == 0 {
		sort.Strings(allIDs)
		return allIDs, nil
	}
	for _, id := range whitelist {
		if _, ok := availSet[id]; !ok {
			return nil, fmt.Errorf("configured emby library %q is no longer available", id)
		}
	}
	return whitelist, nil
}

func embyItemToUpsertParams(serverID string, item emby.Item, syncedAt string) (sqlcgen.UpsertEmbyItemParams, bool) {
	var kind string
	switch item.Type {
	case "Movie":
		kind = "movie"
	case "Series":
		kind = "series"
	case "Season":
		kind = "season"
	case "Episode":
		kind = "episode"
	default:
		return sqlcgen.UpsertEmbyItemParams{}, false
	}

	var parentID *string
	switch {
	case kind == "episode" && item.SeasonID != "":
		v := item.SeasonID
		parentID = &v
	case kind == "season" && item.SeriesID != "":
		v := item.SeriesID
		parentID = &v
	case item.ParentID != "":
		v := item.ParentID
		parentID = &v
	}

	var seriesID *string
	if item.SeriesID != "" {
		v := item.SeriesID
		seriesID = &v
	}

	var year *int64
	if item.ProductionYear != nil {
		v := int64(*item.ProductionYear)
		year = &v
	}

	var seasonNum, epNum, epNumEnd *int64
	switch kind {
	case "season":
		if item.IndexNumber != nil {
			v := int64(*item.IndexNumber)
			seasonNum = &v
		}
	case "episode":
		if item.ParentIndexNumber != nil {
			v := int64(*item.ParentIndexNumber)
			seasonNum = &v
		}
		if item.IndexNumber != nil {
			v := int64(*item.IndexNumber)
			epNum = &v
		}
		if item.IndexNumberEnd != nil {
			v := int64(*item.IndexNumberEnd)
			epNumEnd = &v
		}
	}

	isActual := int64(0)
	if item.IsActual() {
		isActual = 1
	}

	return sqlcgen.UpsertEmbyItemParams{
		ServerID:         serverID,
		ItemID:           item.ID,
		Kind:             kind,
		ParentID:         parentID,
		SeriesID:         seriesID,
		Name:             item.Name,
		OriginalName:     item.OriginalTitle,
		Year:             year,
		PremiereDate:     extractDatePrefix(item.PremiereDate),
		TmdbID:           item.TMDBID(),
		SeasonNumber:     seasonNum,
		EpisodeNumber:    epNum,
		EpisodeNumberEnd: epNumEnd,
		IsActual:         isActual,
		UserPlayed:       0, // Preserved on conflict by UpsertEmbyItem SQL!
		SyncedAt:         syncedAt,
	}, true
}

func filterActualItems(items []sqlcgen.EmbyItem) []sqlcgen.EmbyItem {
	out := make([]sqlcgen.EmbyItem, 0, len(items))
	for _, item := range items {
		if item.IsActual != 0 {
			out = append(out, item)
		}
	}
	return out
}

func filterActualSeasonEpisodes(eps []sqlcgen.EmbyItem) []sqlcgen.EmbyItem {
	out := make([]sqlcgen.EmbyItem, 0, len(eps))
	for _, ep := range eps {
		if ep.IsActual != 0 && ep.EpisodeNumber != nil && *ep.EpisodeNumber > 0 {
			out = append(out, ep)
		}
	}
	return out
}

func extractDatePrefix(raw string) string {
	trimmed := strings.TrimSpace(raw)
	if len(trimmed) >= 10 {
		if _, err := time.Parse("2006-01-02", trimmed[:10]); err == nil {
			return trimmed[:10]
		}
	}
	return ""
}

func parseISODate(raw string) (time.Time, bool) {
	prefix := extractDatePrefix(raw)
	if prefix == "" {
		return time.Time{}, false
	}
	t, err := time.Parse("2006-01-02", prefix)
	if err != nil {
		return time.Time{}, false
	}
	return t, true
}

func absDays(a, b time.Time) int {
	diff := a.Sub(b)
	if diff < 0 {
		diff = -diff
	}
	return int(diff / (24 * time.Hour))
}

func movieMatchesWorkDate(workAirDate, embyPremiere string, embyYear *int64) bool {
	wd, okW := parseISODate(workAirDate)
	ed, okE := parseISODate(embyPremiere)
	if okW && okE {
		return absDays(wd, ed) <= 365
	}
	if okW && embyYear != nil {
		diff := wd.Year() - int(*embyYear)
		return diff >= -1 && diff <= 1
	}
	return true
}

func generateRandomHex(numBytes int) (string, error) {
	buf := make([]byte, numBytes)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return hex.EncodeToString(buf), nil
}

func maxInt64(a, b int64) int64 {
	if a > b {
		return a
	}
	return b
}

func minInt64(a, b int64) int64 {
	if a < b {
		return a
	}
	return b
}
