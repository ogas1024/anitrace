package bangumi

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/proxyhttp"
	"github.com/ogas1024/anitrace/internal/domain"
)

const (
	DefaultBaseURL         = "https://api.bgm.tv"
	DefaultUserAgent       = "ogas1024/AniTrace/0.7.0 (https://github.com/ogas1024/anitrace)"
	MaxCollectionPageLimit = 50
	SearchPageSize         = 20
	EpisodePageLimit       = 100
	MaxEpisodePages        = 20
	MaxCollectionPages     = 200
	MaxResponseBytes       = 2 << 20 // 2 MiB
	DefaultRetryAfter      = 60 * time.Second
	SubjectTypeAnime       = 2
)

// APIError captures an HTTP error response from the Bangumi /v0 API.
type APIError struct {
	StatusCode int
	Message    string
	RetryAfter time.Duration
}

func (e *APIError) Error() string {
	if e.Message != "" {
		return fmt.Sprintf("bangumi api %d: %s", e.StatusCode, e.Message)
	}
	return fmt.Sprintf("bangumi api error: status %d", e.StatusCode)
}

func (e *APIError) IsUnauthorized() bool {
	return e.StatusCode == http.StatusUnauthorized || e.StatusCode == http.StatusForbidden
}

func (e *APIError) IsRateLimited() bool {
	return e.StatusCode == http.StatusTooManyRequests
}

func (e *APIError) IsNotFound() bool {
	return e.StatusCode == http.StatusNotFound
}

func (e *APIError) IsRetryable() bool {
	return e.StatusCode == http.StatusTooManyRequests || e.StatusCode >= 500
}

// User represents the authenticated Bangumi account from GET /v0/me.
type User struct {
	ID       int64  `json:"id"`
	Username string `json:"username"`
	Nickname string `json:"nickname"`
}

// Subject is a normalized Bangumi anime subject (subject_type = 2).
type Subject struct {
	ID            int64
	Type          int
	Name          string
	NameCN        string
	ImageURL      string
	Summary       string
	AirDate       string
	TotalEpisodes int64
	Score         *float64
	Rank          *int64
}

// CollectionEntry is a single item from GET /v0/users/{username}/collections.
type CollectionEntry struct {
	SubjectID int64
	Status    domain.CollectionStatus
	UpdatedAt *time.Time
	Subject   Subject
}

// CollectionPage is a paginated response from GET /v0/users/{username}/collections.
type CollectionPage struct {
	Total  int64
	Limit  int
	Offset int
	Data   []CollectionEntry
}

// EpisodeEntry is a normalized Bangumi episode with optional user collection status.
type EpisodeEntry struct {
	ID        int64
	SubjectID int64
	EpType    int64
	Sort      float64
	Name      string
	NameCN    string
	AirDate   string
	Status    domain.EpisodeStatus
}

// SearchPage is a single read-only search response (max 20 items).
type SearchPage struct {
	Total  int64
	Limit  int
	Offset int
	Data   []Subject
}

// Options configures a Bangumi /v0 HTTP client.
type Options struct {
	BaseURL    string
	Token      string
	UserAgent  string
	HTTPClient *http.Client
	Proxy      domain.OutboundProxyConfig
	Timeout    time.Duration
}

// Client talks to the official Bangumi public /v0 API.
type Client struct {
	baseURL   string
	token     string
	userAgent string
	http      *http.Client
}

// NewClient constructs a Bangumi /v0 API client.
func NewClient(opts Options) (*Client, error) {
	baseURL := strings.TrimRight(strings.TrimSpace(opts.BaseURL), "/")
	if baseURL == "" {
		baseURL = DefaultBaseURL
	}
	ua := strings.TrimSpace(opts.UserAgent)
	if ua == "" {
		ua = DefaultUserAgent
	}

	httpClient := opts.HTTPClient
	if httpClient == nil {
		timeout := opts.Timeout
		if timeout <= 0 {
			timeout = 15 * time.Second
		}
		var err error
		httpClient, err = proxyhttp.BuildClient(opts.Proxy, proxyhttp.ServiceBangumi, proxyhttp.Options{
			Timeout: timeout,
		})
		if err != nil {
			return nil, fmt.Errorf("build bangumi http client: %w", err)
		}
	}

	return &Client{
		baseURL:   baseURL,
		token:     strings.TrimSpace(opts.Token),
		userAgent: ua,
		http:      httpClient,
	}, nil
}

// GetMe validates the token and returns the authenticated Bangumi user identity.
func (c *Client) GetMe(ctx context.Context) (User, error) {
	var raw struct {
		ID       int64  `json:"id"`
		Username string `json:"username"`
		Nickname string `json:"nickname"`
	}
	if err := c.doJSON(ctx, http.MethodGet, "/v0/me", nil, &raw); err != nil {
		return User{}, err
	}
	if raw.ID == 0 || strings.TrimSpace(raw.Username) == "" {
		return User{}, fmt.Errorf("%w: empty user identity from /v0/me", domain.ErrUpstream)
	}
	return User{
		ID:       raw.ID,
		Username: raw.Username,
		Nickname: raw.Nickname,
	}, nil
}

// ListUserCollections fetches one page of anime collections (subject_type=2, max limit 50).
func (c *Client) ListUserCollections(ctx context.Context, username string, limit, offset int) (CollectionPage, error) {
	if strings.TrimSpace(username) == "" {
		return CollectionPage{}, fmt.Errorf("%w: username is required", domain.ErrInvalidArgument)
	}
	if limit <= 0 || limit > MaxCollectionPageLimit {
		limit = MaxCollectionPageLimit
	}
	if offset < 0 {
		offset = 0
	}

	q := url.Values{}
	q.Set("subject_type", strconv.Itoa(SubjectTypeAnime))
	q.Set("limit", strconv.Itoa(limit))
	q.Set("offset", strconv.Itoa(offset))

	path := fmt.Sprintf("/v0/users/%s/collections?%s", url.PathEscape(username), q.Encode())
	var raw struct {
		Total  int64 `json:"total"`
		Limit  int   `json:"limit"`
		Offset int   `json:"offset"`
		Data   []struct {
			SubjectID int64          `json:"subject_id"`
			Type      int            `json:"type"`
			UpdatedAt string         `json:"updated_at"`
			Subject   rawSlimSubject `json:"subject"`
		} `json:"data"`
	}
	if err := c.doJSON(ctx, http.MethodGet, path, nil, &raw); err != nil {
		return CollectionPage{}, err
	}

	entries := make([]CollectionEntry, 0, len(raw.Data))
	for _, item := range raw.Data {
		st, err := mapCollectionTypeFromBangumi(item.Type)
		if err != nil {
			return CollectionPage{}, err
		}
		var updatedAt *time.Time
		if item.UpdatedAt != "" {
			if t, err := time.Parse(time.RFC3339, item.UpdatedAt); err == nil {
				u := t.UTC()
				updatedAt = &u
			}
		}
		subj := item.Subject.toSubject()
		if subj.ID == 0 {
			subj.ID = item.SubjectID
		}
		entries = append(entries, CollectionEntry{
			SubjectID: item.SubjectID,
			Status:    st,
			UpdatedAt: updatedAt,
			Subject:   subj,
		})
	}

	return CollectionPage{
		Total:  raw.Total,
		Limit:  raw.Limit,
		Offset: raw.Offset,
		Data:   entries,
	}, nil
}

// ListAllAnimeCollections paginates through all anime collections for username (50/page)
// and deduplicates entries by subject ID.
func (c *Client) ListAllAnimeCollections(ctx context.Context, username string) ([]CollectionEntry, error) {
	seen := make(map[int64]int)
	var all []CollectionEntry
	offset := 0

	for page := 0; page < MaxCollectionPages; page++ {
		res, err := c.ListUserCollections(ctx, username, MaxCollectionPageLimit, offset)
		if err != nil {
			return nil, err
		}
		if len(res.Data) == 0 {
			if offset < int(res.Total) {
				return nil, fmt.Errorf("%w: premature empty collection page at offset %d (total %d)", domain.ErrUpstream, offset, res.Total)
			}
			break
		}
		for _, entry := range res.Data {
			if idx, dup := seen[entry.SubjectID]; dup {
				all[idx] = entry
			} else {
				seen[entry.SubjectID] = len(all)
				all = append(all, entry)
			}
		}
		offset += len(res.Data)
		if int64(offset) >= res.Total || len(res.Data) < MaxCollectionPageLimit {
			break
		}
	}
	return all, nil
}

// GetSubject fetches full metadata for a single anime subject (type=2).
func (c *Client) GetSubject(ctx context.Context, subjectID int64) (Subject, error) {
	if subjectID <= 0 {
		return Subject{}, fmt.Errorf("%w: subject_id must be positive", domain.ErrInvalidArgument)
	}
	var raw rawFullSubject
	path := fmt.Sprintf("/v0/subjects/%d", subjectID)
	if err := c.doJSON(ctx, http.MethodGet, path, nil, &raw); err != nil {
		return Subject{}, err
	}
	if raw.Type != SubjectTypeAnime {
		return Subject{}, fmt.Errorf("%w: subject %d is not anime (type=%d)", domain.ErrInvalidArgument, subjectID, raw.Type)
	}
	return raw.toSubject(), nil
}

// ListUserSubjectEpisodes fetches all episodes and their collection states for a collected subject.
func (c *Client) ListUserSubjectEpisodes(ctx context.Context, subjectID int64) ([]EpisodeEntry, error) {
	if subjectID <= 0 {
		return nil, fmt.Errorf("%w: subject_id must be positive", domain.ErrInvalidArgument)
	}
	var all []EpisodeEntry
	seen := make(map[int64]struct{})
	offset := 0

	for page := 0; page < MaxEpisodePages; page++ {
		q := url.Values{}
		q.Set("limit", strconv.Itoa(EpisodePageLimit))
		q.Set("offset", strconv.Itoa(offset))
		path := fmt.Sprintf("/v0/users/-/collections/%d/episodes?%s", subjectID, q.Encode())

		var raw struct {
			Total  int64 `json:"total"`
			Limit  int   `json:"limit"`
			Offset int   `json:"offset"`
			Data   []struct {
				Type    int        `json:"type"`
				Episode rawEpisode `json:"episode"`
			} `json:"data"`
		}
		if err := c.doJSON(ctx, http.MethodGet, path, nil, &raw); err != nil {
			return nil, err
		}
		if len(raw.Data) == 0 {
			if offset < int(raw.Total) {
				return nil, fmt.Errorf("%w: premature empty user episodes page at offset %d (total %d)", domain.ErrUpstream, offset, raw.Total)
			}
			break
		}
		for _, item := range raw.Data {
			epStatus, err := mapEpisodeTypeFromBangumi(item.Type)
			if err != nil {
				return nil, err
			}
			if _, dup := seen[item.Episode.ID]; dup {
				continue
			}
			seen[item.Episode.ID] = struct{}{}
			all = append(all, item.Episode.toEpisodeEntry(subjectID, epStatus))
		}
		offset += len(raw.Data)
		if int64(offset) >= raw.Total || len(raw.Data) < EpisodePageLimit {
			break
		}
	}
	return all, nil
}

// ListSubjectEpisodes fetches public episode metadata for an uncollected subject.
func (c *Client) ListSubjectEpisodes(ctx context.Context, subjectID int64) ([]EpisodeEntry, error) {
	if subjectID <= 0 {
		return nil, fmt.Errorf("%w: subject_id must be positive", domain.ErrInvalidArgument)
	}
	var all []EpisodeEntry
	seen := make(map[int64]struct{})
	offset := 0

	for page := 0; page < MaxEpisodePages; page++ {
		q := url.Values{}
		q.Set("subject_id", strconv.FormatInt(subjectID, 10))
		q.Set("limit", strconv.Itoa(EpisodePageLimit))
		q.Set("offset", strconv.Itoa(offset))
		path := "/v0/episodes?" + q.Encode()

		var raw struct {
			Total  int64        `json:"total"`
			Limit  int          `json:"limit"`
			Offset int          `json:"offset"`
			Data   []rawEpisode `json:"data"`
		}
		if err := c.doJSON(ctx, http.MethodGet, path, nil, &raw); err != nil {
			return nil, err
		}
		if len(raw.Data) == 0 {
			if offset < int(raw.Total) {
				return nil, fmt.Errorf("%w: premature empty episodes page at offset %d (total %d)", domain.ErrUpstream, offset, raw.Total)
			}
			break
		}
		for _, item := range raw.Data {
			if _, dup := seen[item.ID]; dup {
				continue
			}
			seen[item.ID] = struct{}{}
			all = append(all, item.toEpisodeEntry(subjectID, domain.EpisodeUncollected))
		}
		offset += len(raw.Data)
		if int64(offset) >= raw.Total || len(raw.Data) < EpisodePageLimit {
			break
		}
	}
	return all, nil
}

// SearchAnime performs a single read-only POST /v0/search/subjects request capped at 20 items/page.
func (c *Client) SearchAnime(ctx context.Context, keyword string, limit, offset int) (SearchPage, error) {
	kw := strings.TrimSpace(keyword)
	if kw == "" {
		return SearchPage{}, fmt.Errorf("%w: search keyword is required", domain.ErrInvalidArgument)
	}
	if limit <= 0 || limit > SearchPageSize {
		limit = SearchPageSize
	}
	if offset < 0 {
		offset = 0
	}

	q := url.Values{}
	q.Set("limit", strconv.Itoa(limit))
	q.Set("offset", strconv.Itoa(offset))
	path := "/v0/search/subjects?" + q.Encode()

	reqBody := struct {
		Keyword string `json:"keyword"`
		Sort    string `json:"sort"`
		Filter  struct {
			Type []int `json:"type"`
		} `json:"filter"`
	}{
		Keyword: kw,
		Sort:    "match",
	}
	reqBody.Filter.Type = []int{SubjectTypeAnime}

	var raw struct {
		Total  int64            `json:"total"`
		Limit  int              `json:"limit"`
		Offset int              `json:"offset"`
		Data   []rawFullSubject `json:"data"`
	}
	if err := c.doJSON(ctx, http.MethodPost, path, reqBody, &raw); err != nil {
		return SearchPage{}, err
	}

	items := make([]Subject, 0, len(raw.Data))
	for _, s := range raw.Data {
		items = append(items, s.toSubject())
	}
	return SearchPage{
		Total:  raw.Total,
		Limit:  limit,
		Offset: offset,
		Data:   items,
	}, nil
}

// UpsertCollection sends a single-shot POST /v0/users/-/collections/{subject_id} with ONLY {"type": N}.
// It never sends rating, comment, tags, or private fields.
func (c *Client) UpsertCollection(ctx context.Context, subjectID int64, status domain.CollectionStatus) error {
	if subjectID <= 0 {
		return fmt.Errorf("%w: subject_id must be positive", domain.ErrInvalidArgument)
	}
	typeCode, err := mapCollectionTypeToBangumi(status)
	if err != nil {
		return err
	}
	body := struct {
		Type int `json:"type"`
	}{Type: typeCode}

	path := fmt.Sprintf("/v0/users/-/collections/%d", subjectID)
	return c.doJSON(ctx, http.MethodPost, path, body, nil)
}

// UpdateEpisode sends a single-shot PUT /v0/users/-/collections/-/episodes/{episode_id} with {"type": N}.
func (c *Client) UpdateEpisode(ctx context.Context, episodeID int64, status domain.EpisodeStatus) error {
	if episodeID <= 0 {
		return fmt.Errorf("%w: episode_id must be positive", domain.ErrInvalidArgument)
	}
	typeCode, err := mapEpisodeTypeToBangumi(status)
	if err != nil {
		return err
	}
	body := struct {
		Type int `json:"type"`
	}{Type: typeCode}

	path := fmt.Sprintf("/v0/users/-/collections/-/episodes/%d", episodeID)
	return c.doJSON(ctx, http.MethodPut, path, body, nil)
}

// BatchUpdateEpisodes sends PATCH /v0/users/-/collections/{subject_id}/episodes with {"episode_id": [...], "type": N}.
func (c *Client) BatchUpdateEpisodes(ctx context.Context, subjectID int64, episodeIDs []int64, status domain.EpisodeStatus) error {
	if subjectID <= 0 {
		return fmt.Errorf("%w: subject_id must be positive", domain.ErrInvalidArgument)
	}
	if len(episodeIDs) == 0 {
		return fmt.Errorf("%w: episode_ids must not be empty", domain.ErrInvalidArgument)
	}
	typeCode, err := mapEpisodeTypeToBangumi(status)
	if err != nil {
		return err
	}
	body := struct {
		EpisodeID []int64 `json:"episode_id"`
		Type      int     `json:"type"`
	}{
		EpisodeID: episodeIDs,
		Type:      typeCode,
	}

	path := fmt.Sprintf("/v0/users/-/collections/%d/episodes", subjectID)
	return c.doJSON(ctx, http.MethodPatch, path, body, nil)
}

func (c *Client) doJSON(ctx context.Context, method, path string, reqPayload any, out any) error {
	var bodyReader io.Reader
	if reqPayload != nil {
		raw, err := json.Marshal(reqPayload)
		if err != nil {
			return fmt.Errorf("marshal bangumi request: %w", err)
		}
		bodyReader = bytes.NewReader(raw)
	}

	req, err := http.NewRequestWithContext(ctx, method, c.baseURL+path, bodyReader)
	if err != nil {
		return fmt.Errorf("create bangumi request: %w", err)
	}
	req.Header.Set("User-Agent", c.userAgent)
	req.Header.Set("Accept", "application/json")
	if reqPayload != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.token != "" {
		req.Header.Set("Authorization", "Bearer "+c.token)
	}

	resp, err := c.http.Do(req)
	if err != nil {
		return fmt.Errorf("%w: %w", domain.ErrUpstream, err)
	}
	defer func() { _ = resp.Body.Close() }()

	respBytes, err := io.ReadAll(io.LimitReader(resp.Body, MaxResponseBytes+1))
	if err != nil {
		return fmt.Errorf("%w: read response body: %w", domain.ErrUpstream, err)
	}
	if len(respBytes) > MaxResponseBytes {
		return fmt.Errorf("%w: response exceeded %d bytes", domain.ErrUpstream, MaxResponseBytes)
	}

	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		apiErr := &APIError{
			StatusCode: resp.StatusCode,
			Message:    extractErrorMessage(respBytes),
		}
		if resp.StatusCode == http.StatusTooManyRequests {
			apiErr.RetryAfter = parseRetryAfter(resp.Header.Get("Retry-After"))
		}
		return apiErr
	}

	if out == nil || resp.StatusCode == http.StatusNoContent || resp.StatusCode == http.StatusAccepted || len(bytes.TrimSpace(respBytes)) == 0 {
		return nil
	}
	if err := json.Unmarshal(respBytes, out); err != nil {
		return fmt.Errorf("%w: decode bangumi response: %w", domain.ErrUpstream, err)
	}
	return nil
}

func extractErrorMessage(body []byte) string {
	var payload struct {
		Title       string `json:"title"`
		Description string `json:"description"`
		Message     string `json:"message"`
	}
	if err := json.Unmarshal(body, &payload); err == nil {
		if payload.Description != "" {
			return payload.Description
		}
		if payload.Message != "" {
			return payload.Message
		}
		if payload.Title != "" {
			return payload.Title
		}
	}
	return strings.TrimSpace(string(body))
}

func parseRetryAfter(header string) time.Duration {
	h := strings.TrimSpace(header)
	if h == "" {
		return DefaultRetryAfter
	}
	if secs, err := strconv.Atoi(h); err == nil && secs > 0 {
		return time.Duration(secs) * time.Second
	}
	if t, err := http.ParseTime(h); err == nil {
		if d := time.Until(t); d > 0 {
			return d
		}
	}
	return DefaultRetryAfter
}

func mapCollectionTypeFromBangumi(t int) (domain.CollectionStatus, error) {
	switch t {
	case 1:
		return domain.StatusWish, nil
	case 2:
		return domain.StatusCompleted, nil
	case 3:
		return domain.StatusWatching, nil
	case 4:
		return domain.StatusOnHold, nil
	case 5:
		return domain.StatusDropped, nil
	default:
		return "", fmt.Errorf("%w: unknown bangumi collection type %d", domain.ErrUpstream, t)
	}
}

func mapCollectionTypeToBangumi(s domain.CollectionStatus) (int, error) {
	switch s {
	case domain.StatusWish:
		return 1, nil
	case domain.StatusCompleted:
		return 2, nil
	case domain.StatusWatching:
		return 3, nil
	case domain.StatusOnHold:
		return 4, nil
	case domain.StatusDropped:
		return 5, nil
	default:
		return 0, fmt.Errorf("%w: invalid collection status %q", domain.ErrInvalidArgument, s)
	}
}

func mapEpisodeTypeFromBangumi(t int) (domain.EpisodeStatus, error) {
	switch t {
	case 0:
		return domain.EpisodeUncollected, nil
	case 1:
		return domain.EpisodeWish, nil
	case 2:
		return domain.EpisodeCompleted, nil
	case 3:
		return domain.EpisodeDropped, nil
	default:
		return "", fmt.Errorf("%w: unknown bangumi episode collection type %d", domain.ErrUpstream, t)
	}
}

func mapEpisodeTypeToBangumi(s domain.EpisodeStatus) (int, error) {
	switch s {
	case domain.EpisodeUncollected:
		return 0, nil
	case domain.EpisodeWish:
		return 1, nil
	case domain.EpisodeCompleted:
		return 2, nil
	case domain.EpisodeDropped:
		return 3, nil
	default:
		return 0, fmt.Errorf("%w: invalid episode status %q", domain.ErrInvalidArgument, s)
	}
}

// IsAPIError extracts *APIError from err if present.
func IsAPIError(err error) (*APIError, bool) {
	var apiErr *APIError
	if errors.As(err, &apiErr) {
		return apiErr, true
	}
	return nil, false
}

// --- Raw JSON decoding helpers ---

type rawImages struct {
	Large  string `json:"large"`
	Common string `json:"common"`
	Medium string `json:"medium"`
	Small  string `json:"small"`
	Grid   string `json:"grid"`
}

func (img rawImages) best() string {
	for _, u := range []string{img.Common, img.Large, img.Medium, img.Small, img.Grid} {
		if strings.TrimSpace(u) != "" {
			return u
		}
	}
	return ""
}

type rawSlimSubject struct {
	ID           int64     `json:"id"`
	Type         int       `json:"type"`
	Name         string    `json:"name"`
	NameCN       string    `json:"name_cn"`
	ShortSummary string    `json:"short_summary"`
	Date         string    `json:"date"`
	Images       rawImages `json:"images"`
	Eps          int64     `json:"eps"`
	Score        *float64  `json:"score"`
	Rank         *int64    `json:"rank"`
}

func (s rawSlimSubject) toSubject() Subject {
	return Subject{
		ID:            s.ID,
		Type:          s.Type,
		Name:          s.Name,
		NameCN:        s.NameCN,
		ImageURL:      s.Images.best(),
		Summary:       s.ShortSummary,
		AirDate:       s.Date,
		TotalEpisodes: s.Eps,
		Score:         s.Score,
		Rank:          s.Rank,
	}
}

type rawFullSubject struct {
	ID            int64     `json:"id"`
	Type          int       `json:"type"`
	Name          string    `json:"name"`
	NameCN        string    `json:"name_cn"`
	Summary       string    `json:"summary"`
	Date          string    `json:"date"`
	Images        rawImages `json:"images"`
	Image         string    `json:"image"` // search endpoint sometimes uses singular "image"
	Eps           int64     `json:"eps"`
	TotalEpisodes int64     `json:"total_episodes"`
	Rating        *struct {
		Rank  int64   `json:"rank"`
		Score float64 `json:"score"`
	} `json:"rating"`
	Score *float64 `json:"score"`
	Rank  *int64   `json:"rank"`
}

func (s rawFullSubject) toSubject() Subject {
	img := s.Images.best()
	if img == "" {
		img = s.Image
	}
	totalEps := s.TotalEpisodes
	if totalEps == 0 {
		totalEps = s.Eps
	}
	score := s.Score
	rank := s.Rank
	if s.Rating != nil {
		if score == nil && s.Rating.Score > 0 {
			v := s.Rating.Score
			score = &v
		}
		if rank == nil && s.Rating.Rank > 0 {
			v := s.Rating.Rank
			rank = &v
		}
	}
	return Subject{
		ID:            s.ID,
		Type:          s.Type,
		Name:          s.Name,
		NameCN:        s.NameCN,
		ImageURL:      img,
		Summary:       s.Summary,
		AirDate:       s.Date,
		TotalEpisodes: totalEps,
		Score:         score,
		Rank:          rank,
	}
}

type rawEpisode struct {
	ID        int64   `json:"id"`
	SubjectID int64   `json:"subject_id"`
	Type      int64   `json:"type"`
	Sort      float64 `json:"sort"`
	Name      string  `json:"name"`
	NameCN    string  `json:"name_cn"`
	AirDate   string  `json:"airdate"`
}

func (e rawEpisode) toEpisodeEntry(fallbackSubjectID int64, status domain.EpisodeStatus) EpisodeEntry {
	sid := e.SubjectID
	if sid == 0 {
		sid = fallbackSubjectID
	}
	return EpisodeEntry{
		ID:        e.ID,
		SubjectID: sid,
		EpType:    e.Type,
		Sort:      e.Sort,
		Name:      e.Name,
		NameCN:    e.NameCN,
		AirDate:   e.AirDate,
		Status:    status,
	}
}
