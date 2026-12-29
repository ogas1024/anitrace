package domain

import "time"

// BackupFormatVersion is the canonical v0.7 JSON backup schema version.
// v1/v2 belong to legacy Python exports; v3 captures the flat v0.7 SQLite model
// (works, episodes, resource_notes, media_bindings, footprints) while strictly
// excluding all credentials, password hashes, sessions, and API tokens.
const BackupFormatVersion = 3

// BackupDocument is the versioned full JSON backup payload.
type BackupDocument struct {
	_             struct{}             `additionalProperties:"false"`
	FormatVersion int                  `json:"format_version"`
	AppVersion    string               `json:"app_version,omitempty"`
	ExportedAt    time.Time            `json:"exported_at"`
	Works         []BackupWork         `json:"works" nullable:"false"`
	Episodes      []BackupEpisode      `json:"episodes" nullable:"false"`
	ResourceNotes []BackupResourceNote `json:"resource_notes" nullable:"false"`
	MediaBindings []BackupMediaBinding `json:"media_bindings" nullable:"false"`
	Footprints    []BackupFootprint    `json:"footprints" nullable:"false"`
}

// BackupWork is a portable Work record inside a BackupDocument.
type BackupWork struct {
	_                struct{}          `additionalProperties:"false"`
	ID               string            `json:"id"`
	BangumiSubjectID int64             `json:"bangumi_subject_id"`
	Name             string            `json:"name"`
	NameCN           string            `json:"name_cn"`
	ImageURL         string            `json:"image_url"`
	Summary          string            `json:"summary"`
	AirDate          string            `json:"air_date"`
	TotalEpisodes    int64             `json:"total_episodes"`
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

// BackupEpisode is a portable Episode record inside a BackupDocument.
type BackupEpisode struct {
	_                struct{}      `additionalProperties:"false"`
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

// BackupResourceNote is a portable ResourceNote record inside a BackupDocument.
type BackupResourceNote struct {
	_           struct{}     `additionalProperties:"false"`
	WorkID      string       `json:"work_id"`
	SourceURL   *string      `json:"source_url,omitempty"`
	SourceTitle *string      `json:"source_title,omitempty"`
	Tags        ResourceTags `json:"tags"`
	Note        string       `json:"note"`
	UpdatedAt   time.Time    `json:"updated_at"`
}

// BackupMediaBinding is a portable MediaBinding record inside a BackupDocument.
type BackupMediaBinding struct {
	_            struct{}           `additionalProperties:"false"`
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
}

// BackupFootprint is a portable Footprint record inside a BackupDocument.
type BackupFootprint struct {
	_            struct{}        `additionalProperties:"false"`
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

// BackupRestoreSummary reports how many records were restored into an empty database.
type BackupRestoreSummary struct {
	FormatVersion         int `json:"format_version"`
	WorksRestored         int `json:"works_restored"`
	EpisodesRestored      int `json:"episodes_restored"`
	ResourceNotesRestored int `json:"resource_notes_restored"`
	MediaBindingsRestored int `json:"media_bindings_restored"`
	FootprintsRestored    int `json:"footprints_restored"`
}
