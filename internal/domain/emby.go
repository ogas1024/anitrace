package domain

import "time"

// MediaBindingKind enumerates the Emby target granularity of a MediaBinding.
type MediaBindingKind string

const (
	MediaBindingMovie  MediaBindingKind = "movie"
	MediaBindingSeason MediaBindingKind = "season"
)

func (k MediaBindingKind) Valid() bool {
	return k == MediaBindingMovie || k == MediaBindingSeason
}

// MediaBindingSource indicates whether a binding was auto-matched or manually confirmed.
type MediaBindingSource string

const (
	MediaBindingAuto   MediaBindingSource = "auto"
	MediaBindingManual MediaBindingSource = "manual"
)

func (s MediaBindingSource) Valid() bool {
	return s == MediaBindingAuto || s == MediaBindingManual
}

// MediaBinding links a Work to a concrete Emby movie or season (with optional episode range).
type MediaBinding struct {
	ID           string             `json:"id"`
	WorkID       string             `json:"work_id"`
	ServerID     string             `json:"server_id"`
	EmbyItemID   string             `json:"emby_item_id"`
	Kind         MediaBindingKind   `json:"kind"`
	TMDBID       string             `json:"tmdb_id,omitempty"`
	SeasonNumber *int64             `json:"season_number,omitempty"`
	EpisodeStart *int64             `json:"episode_start,omitempty"`
	EpisodeEnd   *int64             `json:"episode_end,omitempty"`
	Source       MediaBindingSource `json:"source"`
	ConfirmedAt  time.Time          `json:"confirmed_at"`
	// Enriched display metadata from emby_items when available.
	EmbyName       string `json:"emby_name,omitempty"`
	EmbySeriesID   string `json:"emby_series_id,omitempty"`
	EmbySeriesName string `json:"emby_series_name,omitempty"`
}

// EmbyConfigStatus exposes non-secret Emby integration state and sync diagnostics.
type EmbyConfigStatus struct {
	Connected          bool       `json:"connected"`
	BaseURL            string     `json:"base_url,omitempty"`
	ServerID           string     `json:"server_id,omitempty"`
	ServerName         string     `json:"server_name,omitempty"`
	LibraryIDs         []string   `json:"library_ids"`
	WatchSyncEnabled   bool       `json:"watch_sync_enabled"`
	WatchUserID        string     `json:"watch_user_id,omitempty"`
	WatchUserName      string     `json:"watch_user_name,omitempty"`
	WatchBaselineDone  bool       `json:"watch_baseline_done"`
	WatchPollMinutes   int        `json:"watch_poll_minutes"`
	HasWebhookSecret   bool       `json:"has_webhook_secret"`
	WebhookPath        string     `json:"webhook_path"`
	WebhookSecret      string     `json:"webhook_secret,omitempty"` // Only returned once on configure/rotate
	LastSyncAt         *time.Time `json:"last_sync_at,omitempty"`
	LastSyncOK         bool       `json:"last_sync_ok"`
	LastSyncError      string     `json:"last_sync_error,omitempty"`
	LastWatchPollAt    *time.Time `json:"last_watch_poll_at,omitempty"`
	LastWatchPollError string     `json:"last_watch_poll_error,omitempty"`
}

// TMDBConfigStatus exposes non-secret optional TMDB configuration state.
type TMDBConfigStatus struct {
	Configured bool       `json:"configured"`
	UpdatedAt  *time.Time `json:"updated_at,omitempty"`
}

// EmbyLibraryInfo is a selectable Emby media library folder.
type EmbyLibraryInfo struct {
	ID             string `json:"id"`
	Name           string `json:"name"`
	CollectionType string `json:"collection_type,omitempty"`
}

// EmbyUserInfo is a selectable Emby user for one-way watch sync.
type EmbyUserInfo struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

// EmbyCatalogItem represents a local snapshot Movie or Series for visual manual binding.
type EmbyCatalogItem struct {
	ServerID     string `json:"server_id"`
	ItemID       string `json:"item_id"`
	Kind         string `json:"kind"` // "movie" or "series"
	Name         string `json:"name"`
	OriginalName string `json:"original_name,omitempty"`
	Year         *int64 `json:"year,omitempty"`
	PremiereDate string `json:"premiere_date,omitempty"`
	TMDBID       string `json:"tmdb_id,omitempty"`
	IsActual     bool   `json:"is_actual"`
}

// EmbySeasonPreview represents a synced Emby season (including Season 00 Specials) for visual picking.
type EmbySeasonPreview struct {
	ServerID           string `json:"server_id"`
	ItemID             string `json:"item_id"`
	SeriesID           string `json:"series_id"`
	Name               string `json:"name"`
	SeasonNumber       *int64 `json:"season_number,omitempty"`
	PremiereDate       string `json:"premiere_date,omitempty"`
	ActualEpisodeCount int64  `json:"actual_episode_count"`
}

// EmbyEpisodePreview represents a synced Emby episode inside a season for range picking.
type EmbyEpisodePreview struct {
	ServerID         string `json:"server_id"`
	ItemID           string `json:"item_id"`
	SeasonID         string `json:"season_id"`
	SeriesID         string `json:"series_id"`
	Name             string `json:"name"`
	SeasonNumber     *int64 `json:"season_number,omitempty"`
	EpisodeNumber    *int64 `json:"episode_number,omitempty"`
	EpisodeNumberEnd *int64 `json:"episode_number_end,omitempty"`
	PremiereDate     string `json:"premiere_date,omitempty"`
	IsActual         bool   `json:"is_actual"`
	UserPlayed       bool   `json:"user_played"`
}

// EmbySyncSummary summarizes one Emby library snapshot & matching run.
type EmbySyncSummary struct {
	ServerID          string `json:"server_id"`
	SnapshotItems     int    `json:"snapshot_items"`
	WorksEvaluated    int    `json:"works_evaluated"`
	WorksInLibrary    int    `json:"works_in_library"`
	WorksMissing      int    `json:"works_missing"`
	WorksAmbiguous    int    `json:"works_ambiguous"`
	ManualPreserved   int    `json:"manual_preserved"`
	AutoBindingsSaved int    `json:"auto_bindings_saved"`
}

// EmbyWatchPollSummary summarizes one Emby UserData.Played poll or baseline pass.
type EmbyWatchPollSummary struct {
	BaselineEstablished bool `json:"baseline_established"`
	PlayedItemsChecked  int  `json:"played_items_checked"`
	NewlyPlayedItems    int  `json:"newly_played_items"`
	EpisodesMarked      int  `json:"episodes_marked"`
	WorksPromoted       int  `json:"works_promoted"`
}

// EmbyWebhookResult reports how an inbound Emby webhook wakeup was handled.
type EmbyWebhookResult struct {
	Accepted bool   `json:"accepted"`
	Enqueued bool   `json:"enqueued"`
	Ignored  bool   `json:"ignored"`
	Reason   string `json:"reason,omitempty"`
}
