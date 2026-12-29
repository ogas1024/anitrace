package domain

import "time"

// Work is the local representation of a Bangumi anime subject (subject_type=2).
type Work struct {
	ID               string            `json:"id"`
	BangumiSubjectID int64             `json:"bangumi_subject_id"`
	Name             string            `json:"name"`
	NameCN           string            `json:"name_cn"`
	ImageURL         string            `json:"image_url"`
	Summary          string            `json:"summary"`
	AirDate          string            `json:"air_date"`
	TotalEpisodes    int64             `json:"total_episodes"`
	WatchedEpisodes  int64             `json:"watched_episodes"`
	Score            *float64          `json:"score,omitempty"`
	Rank             *int64            `json:"rank,omitempty"`
	Status           *CollectionStatus `json:"status,omitempty"`
	CollectedAt      *time.Time        `json:"collected_at,omitempty"`
	BangumiUpdatedAt *time.Time        `json:"bangumi_updated_at,omitempty"`
	TMDBOverride     *string           `json:"tmdb_override,omitempty"`
	TMDBResolved     *string           `json:"tmdb_resolved,omitempty"`
	MediaStatus      MediaStatus       `json:"media_status"`
	CreatedAt        time.Time         `json:"created_at"`
	UpdatedAt        time.Time         `json:"updated_at"`
}

// Episode represents a single Bangumi episode cached for a Work.
type Episode struct {
	ID               string        `json:"id"`
	WorkID           string        `json:"work_id"`
	BangumiEpisodeID int64         `json:"bangumi_episode_id"`
	EpType           int64         `json:"ep_type"`
	Sort             float64       `json:"sort"`
	Name             string        `json:"name"`
	NameCN           string        `json:"name_cn"`
	AirDate          string        `json:"air_date"`
	Status           EpisodeStatus `json:"status"`
	UpdatedAt        time.Time     `json:"updated_at"`
}

// WorkDetail combines a Work with its cached episodes, current resource note, media bindings, and completion hints.
type WorkDetail struct {
	Work                   Work           `json:"work"`
	Episodes               []Episode      `json:"episodes"`
	Resource               ResourceNote   `json:"resource"`
	MediaBindings          []MediaBinding `json:"media_bindings"`
	MainEpisodesTotal      int64          `json:"main_episodes_total"`
	MainEpisodesWatched    int64          `json:"main_episodes_watched"`
	AllMainEpisodesWatched bool           `json:"all_main_episodes_watched"`
}

// WorkListPage is a paginated list of works for the collection wall.
type WorkListPage struct {
	Items    []Work `json:"items"`
	Total    int64  `json:"total"`
	Page     int    `json:"page"`
	PageSize int    `json:"page_size"`
}

// BangumiConfigStatus describes the current Bangumi integration status (secrets never exposed).
type BangumiConfigStatus struct {
	Connected         bool       `json:"connected"`
	UserID            int64      `json:"user_id,omitempty"`
	Username          string     `json:"username,omitempty"`
	Nickname          string     `json:"nickname,omitempty"`
	InitialSyncDone   bool       `json:"initial_sync_done"`
	LastSyncAt        *time.Time `json:"last_sync_at,omitempty"`
	LastSyncError     string     `json:"last_sync_error,omitempty"`
	WritePaused       bool       `json:"write_paused"`
	WritePausedReason string     `json:"write_paused_reason,omitempty"`
}

// BangumiSearchItem is a single read-only Bangumi search result annotated with local collection status.
type BangumiSearchItem struct {
	BangumiSubjectID int64             `json:"bangumi_subject_id"`
	Name             string            `json:"name"`
	NameCN           string            `json:"name_cn"`
	ImageURL         string            `json:"image_url"`
	Summary          string            `json:"summary"`
	AirDate          string            `json:"air_date"`
	TotalEpisodes    int64             `json:"total_episodes"`
	Score            *float64          `json:"score,omitempty"`
	Rank             *int64            `json:"rank,omitempty"`
	LocalWorkID      *string           `json:"local_work_id,omitempty"`
	LocalStatus      *CollectionStatus `json:"local_status,omitempty"`
}

// BangumiSearchResult is a paginated read-only search response (20 items/page).
type BangumiSearchResult struct {
	Items    []BangumiSearchItem `json:"items"`
	Total    int64               `json:"total"`
	Page     int                 `json:"page"`
	PageSize int                 `json:"page_size"`
}

// Footprint is a single flat watching event.
type Footprint struct {
	ID           string          `json:"id"`
	WorkID       string          `json:"work_id"`
	Kind         FootprintKind   `json:"kind"`
	EpisodeID    *string         `json:"episode_id,omitempty"`
	EpisodeSort  *float64        `json:"episode_sort,omitempty"`
	OccurredDate string          `json:"occurred_date"`
	OccurredAt   time.Time       `json:"occurred_at"`
	Source       FootprintSource `json:"source"`
	CreatedAt    time.Time       `json:"created_at"`
}

// FootprintGroup folds same-day events for a single work (e.g. "EP 1–12 · 已看完").
type FootprintGroup struct {
	OccurredDate   string      `json:"occurred_date"`
	WorkID         string      `json:"work_id"`
	WorkName       string      `json:"work_name"`
	WorkNameCN     string      `json:"work_name_cn"`
	WorkImageURL   string      `json:"work_image_url"`
	EpisodeLabel   string      `json:"episode_label,omitempty"`
	WorkCompleted  bool        `json:"work_completed"`
	Summary        string      `json:"summary"`
	EpisodeCount   int         `json:"episode_count"`
	LatestOccurred time.Time   `json:"latest_occurred_at"`
	Items          []Footprint `json:"items"`
}

// FootprintYearSummary summarizes watching activity for a single calendar year.
type FootprintYearSummary struct {
	Year            int   `json:"year"`
	WorksCompleted  int64 `json:"works_completed"`
	EpisodesWatched int64 `json:"episodes_watched"`
	ActiveDays      int64 `json:"active_days"`
}

// FootprintTimeline is the response for /api/v1/footprints.
type FootprintTimeline struct {
	Groups         []FootprintGroup      `json:"groups"`
	Summary        *FootprintYearSummary `json:"summary,omitempty"`
	AvailableYears []int                 `json:"available_years"`
}

// JobInfo exposes non-sensitive worker queue job status for the settings panel.
type JobInfo struct {
	ID          string    `json:"id"`
	Kind        string    `json:"kind"`
	DedupeKey   *string   `json:"dedupe_key,omitempty"`
	State       JobState  `json:"state"`
	Attempts    int64     `json:"attempts"`
	MaxAttempts int64     `json:"max_attempts"`
	RunAfter    time.Time `json:"run_after"`
	LastError   *string   `json:"last_error,omitempty"`
	CreatedAt   time.Time `json:"created_at"`
	UpdatedAt   time.Time `json:"updated_at"`
}
