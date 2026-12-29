package domain

import "time"

type TokenScope string

const (
	ScopeReadOnly  TokenScope = "read_only"
	ScopeReadWrite TokenScope = "read_write"
)

func (s TokenScope) Valid() bool {
	return s == ScopeReadOnly || s == ScopeReadWrite
}

type CollectionStatus string

const (
	StatusWish      CollectionStatus = "wish"
	StatusWatching  CollectionStatus = "watching"
	StatusCompleted CollectionStatus = "completed"
	StatusOnHold    CollectionStatus = "on_hold"
	StatusDropped   CollectionStatus = "dropped"
)

func (s CollectionStatus) Valid() bool {
	switch s {
	case StatusWish, StatusWatching, StatusCompleted, StatusOnHold, StatusDropped:
		return true
	default:
		return false
	}
}

type EpisodeStatus string

const (
	EpisodeUncollected EpisodeStatus = "uncollected"
	EpisodeWish        EpisodeStatus = "wish"
	EpisodeCompleted   EpisodeStatus = "completed"
	EpisodeDropped     EpisodeStatus = "dropped"
)

func (s EpisodeStatus) Valid() bool {
	switch s {
	case EpisodeUncollected, EpisodeWish, EpisodeCompleted, EpisodeDropped:
		return true
	default:
		return false
	}
}

type MediaStatus string

const (
	MediaInLibrary MediaStatus = "in_library"
	MediaMissing   MediaStatus = "missing"
	MediaAmbiguous MediaStatus = "ambiguous"
	MediaUnknown   MediaStatus = "unknown"
)

func (s MediaStatus) Valid() bool {
	switch s {
	case MediaInLibrary, MediaMissing, MediaAmbiguous, MediaUnknown:
		return true
	default:
		return false
	}
}

type FootprintKind string

const (
	FootprintEpisodeWatched FootprintKind = "episode_watched"
	FootprintWorkCompleted  FootprintKind = "work_completed"
)

func (k FootprintKind) Valid() bool {
	return k == FootprintEpisodeWatched || k == FootprintWorkCompleted
}

type FootprintSource string

const (
	FootprintSourceWeb    FootprintSource = "web"
	FootprintSourceEmby   FootprintSource = "emby"
	FootprintSourceManual FootprintSource = "manual"
)

func (s FootprintSource) Valid() bool {
	return s == FootprintSourceWeb || s == FootprintSourceEmby || s == FootprintSourceManual
}

type JobState string

const (
	JobQueued    JobState = "queued"
	JobRunning   JobState = "running"
	JobFailed    JobState = "failed"
	JobSucceeded JobState = "succeeded"
)

// Principal represents an authenticated caller (either admin session or Bearer API token).
type Principal struct {
	Kind      string     // "session" or "api_token"
	UserID    string     // set for admin session
	Username  string     // set for admin session
	TokenID   string     // set for api_token
	TokenName string     // set for api_token
	Scope     TokenScope // "read_write" for session; token's scope for api_token
}

func (p Principal) CanWrite() bool {
	return p.Scope == ScopeReadWrite
}

func (p Principal) IsSession() bool {
	return p.Kind == "session"
}

// OutboundProxyConfig describes unified outbound proxy settings with per-service routing toggles.
type OutboundProxyConfig struct {
	URL           string `json:"url"`
	UseForBangumi bool   `json:"use_for_bangumi"`
	UseForScraper bool   `json:"use_for_scraper"`
	UseForTMDB    bool   `json:"use_for_tmdb"`
}

// AppSettings holds user-facing preferences and masked proxy configuration.
type AppSettings struct {
	ShowBangumiRating bool                `json:"show_bangumi_rating"`
	Proxy             OutboundProxyConfig `json:"proxy"`
	HasProxyURL       bool                `json:"has_proxy_url"`
	UpdatedAt         *time.Time          `json:"updated_at,omitempty"`
}

// APITokenInfo is the non-secret metadata of an issued API token.
type APITokenInfo struct {
	ID          string     `json:"id"`
	Name        string     `json:"name"`
	Scope       TokenScope `json:"scope"`
	TokenPrefix string     `json:"token_prefix"`
	LastUsedAt  *time.Time `json:"last_used_at,omitempty"`
	RevokedAt   *time.Time `json:"revoked_at,omitempty"`
	CreatedAt   time.Time  `json:"created_at"`
}
