package emby

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/proxyhttp"
	"github.com/ogas1024/anitrace/internal/domain"
)

const (
	defaultTimeout     = 20 * time.Second
	maxResponseBytes   = 4 * 1024 * 1024
	defaultPageSize    = 200
	maxPagesPerQuery   = 500
	snapshotItemFields = "ProviderIds,OriginalTitle,PremiereDate,MediaSources"
)

var (
	numericTMDBRe  = regexp.MustCompile(`^[1-9][0-9]*$`)
	validProtocols = map[string]struct{}{
		"File": {}, "Http": {}, "Rtmp": {}, "Rtsp": {}, "Udp": {}, "Rtp": {}, "Ftp": {}, "Mms": {},
	}
)

// APIError captures non-200 HTTP responses from Emby.
type APIError struct {
	StatusCode int
	RetryAfter time.Duration
	Message    string
}

func (e *APIError) Error() string {
	if e.Message != "" {
		return fmt.Sprintf("emby API error (HTTP %d): %s", e.StatusCode, e.Message)
	}
	return fmt.Sprintf("emby API error (HTTP %d)", e.StatusCode)
}

func (e *APIError) IsUnauthorized() bool {
	return e.StatusCode == http.StatusUnauthorized || e.StatusCode == http.StatusForbidden
}

func (e *APIError) IsRateLimited() bool {
	return e.StatusCode == http.StatusTooManyRequests
}

// IsAPIError extracts an *APIError from err if present.
func IsAPIError(err error) (*APIError, bool) {
	var apiErr *APIError
	if errors.As(err, &apiErr) {
		return apiErr, true
	}
	return nil, false
}

// ServerInfo represents read-only Emby server identity from GET /System/Info.
type ServerInfo struct {
	ID         string `json:"Id"`
	ServerName string `json:"ServerName"`
	Version    string `json:"Version"`
}

// LibraryFolder represents an Emby media folder from GET /Library/MediaFolders.
type LibraryFolder struct {
	ID             string `json:"Id"`
	Name           string `json:"Name"`
	CollectionType string `json:"CollectionType"`
}

// User represents a read-only Emby user account from GET /Users.
type User struct {
	ID   string `json:"Id"`
	Name string `json:"Name"`
}

// MediaSource intentionally omits file paths, stream URLs, and auth headers.
type MediaSource struct {
	Type     string `json:"Type"`
	ID       string `json:"Id"`
	Protocol string `json:"Protocol"`
	ItemID   string `json:"ItemId"`
}

// UserData captures read-only playback completion state for a specific Emby user.
type UserData struct {
	Played                bool   `json:"Played"`
	PlayCount             int    `json:"PlayCount"`
	LastPlayedDate        string `json:"LastPlayedDate"`
	PlaybackPositionTicks int64  `json:"PlaybackPositionTicks"`
}

// Item is a sanitized Emby media node (Movie, Series, Season, or Episode).
// Paths, stream URLs, and playback endpoints are intentionally excluded.
type Item struct {
	ID                string            `json:"Id"`
	Name              string            `json:"Name"`
	OriginalTitle     string            `json:"OriginalTitle"`
	Type              string            `json:"Type"`
	ServerID          string            `json:"ServerId"`
	ProductionYear    *int              `json:"ProductionYear"`
	PremiereDate      string            `json:"PremiereDate"`
	ProviderIDs       map[string]string `json:"ProviderIds"`
	IndexNumber       *int              `json:"IndexNumber"`
	IndexNumberEnd    *int              `json:"IndexNumberEnd"`
	ParentIndexNumber *int              `json:"ParentIndexNumber"`
	ParentID          string            `json:"ParentId"`
	SeriesID          string            `json:"SeriesId"`
	SeasonID          string            `json:"SeasonId"`
	LocationType      string            `json:"LocationType"`
	IsVirtualItem     *bool             `json:"IsVirtualItem"`
	MediaSources      []MediaSource     `json:"MediaSources"`
	UserData          *UserData         `json:"UserData"`
}

// TMDBID extracts a valid positive numeric TMDB ID from ProviderIds (case-insensitive).
func (i Item) TMDBID() string {
	for k, v := range i.ProviderIDs {
		if strings.EqualFold(k, "tmdb") {
			trimmed := strings.TrimSpace(v)
			if numericTMDBRe.MatchString(trimmed) {
				return trimmed
			}
		}
	}
	return ""
}

// IsActual reports whether this item represents actual non-virtual media
// (including STRM/Remote files, excluding Virtual/Placeholder stubs).
func (i Item) IsActual() bool {
	if i.IsVirtualItem != nil && *i.IsVirtualItem {
		return false
	}
	if strings.EqualFold(i.LocationType, "Virtual") {
		return false
	}
	if i.Type == "Series" || i.Type == "Season" {
		return true
	}
	if i.LocationType == "FileSystem" || i.LocationType == "Remote" {
		return true
	}
	if len(i.MediaSources) > 0 {
		allPlaceholder := true
		for _, src := range i.MediaSources {
			if src.Type != "Placeholder" {
				allPlaceholder = false
			}
			_, okProto := validProtocols[src.Protocol]
			if src.Type == "Default" && src.ID != "" && okProto && (src.ItemID == "" || src.ItemID == i.ID) {
				return true
			}
		}
		if allPlaceholder {
			return false
		}
	}
	return false
}

// Options configures the direct intranet Emby read-only client.
type Options struct {
	BaseURL    string
	APIKey     string
	Timeout    time.Duration
	HTTPClient *http.Client
}

// Client is a strictly read-only, intranet-direct Emby REST API client.
type Client struct {
	baseURL    string
	apiKey     string
	httpClient *http.Client
}

// NormalizeBaseURL validates and normalizes an Emby server base URL.
// It ensures http/https scheme, forbids embedded credentials, and appends /emby if missing.
func NormalizeBaseURL(raw string) (string, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return "", fmt.Errorf("%w: emby base URL is required", domain.ErrInvalidArgument)
	}
	u, err := url.Parse(trimmed)
	if err != nil {
		return "", fmt.Errorf("%w: invalid emby base URL", domain.ErrInvalidArgument)
	}
	scheme := strings.ToLower(u.Scheme)
	if scheme != "http" && scheme != "https" {
		return "", fmt.Errorf("%w: emby base URL must use http or https", domain.ErrInvalidArgument)
	}
	if u.User != nil {
		return "", fmt.Errorf("%w: emby base URL must not contain credentials", domain.ErrInvalidArgument)
	}
	if u.Hostname() == "" {
		return "", fmt.Errorf("%w: emby base URL host is required", domain.ErrInvalidArgument)
	}
	u.RawQuery = ""
	u.Fragment = ""
	cleaned := strings.TrimRight(u.String(), "/")
	if !strings.HasSuffix(strings.ToLower(cleaned), "/emby") {
		cleaned += "/emby"
	}
	return cleaned, nil
}

// NewClient constructs a direct intranet Emby client (never routes through outbound proxy, never follows redirects).
func NewClient(opts Options) (*Client, error) {
	baseURL, err := NormalizeBaseURL(opts.BaseURL)
	if err != nil {
		return nil, err
	}
	apiKey := strings.TrimSpace(opts.APIKey)
	if apiKey == "" {
		return nil, fmt.Errorf("%w: emby API key is required", domain.ErrInvalidArgument)
	}

	httpClient := opts.HTTPClient
	if httpClient == nil {
		timeout := opts.Timeout
		if timeout <= 0 {
			timeout = defaultTimeout
		}
		// Emby always connects directly over the intranet (e.g. Docker media-net), never via outbound proxy.
		httpClient, err = proxyhttp.BuildClient(domain.OutboundProxyConfig{}, proxyhttp.ServiceDirect, proxyhttp.Options{
			Timeout:         timeout,
			AllowPrivateIPs: true,
			NoRedirects:     true,
		})
		if err != nil {
			return nil, fmt.Errorf("build emby http client: %w", err)
		}
	}

	return &Client{
		baseURL:    baseURL,
		apiKey:     apiKey,
		httpClient: httpClient,
	}, nil
}

// GetServerInfo verifies connectivity and returns the Emby server's immutable ID and name.
func (c *Client) GetServerInfo(ctx context.Context) (ServerInfo, error) {
	var info ServerInfo
	if err := c.getJSON(ctx, "/System/Info", nil, &info); err != nil {
		return ServerInfo{}, err
	}
	if strings.TrimSpace(info.ID) == "" {
		return ServerInfo{}, fmt.Errorf("emby System/Info returned empty server Id")
	}
	return info, nil
}

// ListLibraries returns all visible media folders from GET /Library/MediaFolders.
func (c *Client) ListLibraries(ctx context.Context) ([]LibraryFolder, error) {
	var resp struct {
		Items            []LibraryFolder `json:"Items"`
		TotalRecordCount int             `json:"TotalRecordCount"`
	}
	if err := c.getJSON(ctx, "/Library/MediaFolders", nil, &resp); err != nil {
		return nil, err
	}
	seen := make(map[string]struct{}, len(resp.Items))
	out := make([]LibraryFolder, 0, len(resp.Items))
	for _, folder := range resp.Items {
		if folder.ID == "" {
			continue
		}
		if _, dup := seen[folder.ID]; dup {
			return nil, fmt.Errorf("emby Library/MediaFolders returned duplicate library id %q", folder.ID)
		}
		seen[folder.ID] = struct{}{}
		out = append(out, folder)
	}
	return out, nil
}

// ListUsers returns Emby users visible to the configured API key.
func (c *Client) ListUsers(ctx context.Context) ([]User, error) {
	var users []User
	if err := c.getJSON(ctx, "/Users", nil, &users); err != nil {
		return nil, err
	}
	out := make([]User, 0, len(users))
	for _, u := range users {
		if strings.TrimSpace(u.ID) != "" {
			out = append(out, u)
		}
	}
	return out, nil
}

// ListLibrarySnapshot fetches all Movie, Series, Season, and Episode nodes across the authorized library IDs.
func (c *Client) ListLibrarySnapshot(ctx context.Context, serverID string, libraryIDs []string) ([]Item, error) {
	byID := make(map[string]Item)
	order := make([]string, 0)

	for _, libID := range libraryIDs {
		params := url.Values{}
		params.Set("ParentId", libID)
		params.Set("IncludeItemTypes", "Movie,Series,Season,Episode")
		params.Set("Recursive", "true")
		params.Set("Fields", snapshotItemFields)
		params.Set("SortBy", "SortName")
		params.Set("SortOrder", "Ascending")

		items, err := c.listAllPages(ctx, "/Items", serverID, params)
		if err != nil {
			return nil, err
		}
		for _, item := range items {
			if item.Type != "Movie" && item.Type != "Series" && item.Type != "Season" && item.Type != "Episode" {
				continue
			}
			if _, exists := byID[item.ID]; !exists {
				order = append(order, item.ID)
			}
			byID[item.ID] = item
		}
	}

	out := make([]Item, 0, len(order))
	for _, id := range order {
		out = append(out, byID[id])
	}
	return out, nil
}

// ListUserPlayedItems fetches all Movie and Episode items marked as Played for a specific Emby user
// within the authorized libraries. Callers still verify item.UserData != nil && item.UserData.Played.
func (c *Client) ListUserPlayedItems(ctx context.Context, serverID, userID string, libraryIDs []string) ([]Item, error) {
	if strings.TrimSpace(userID) == "" {
		return nil, fmt.Errorf("%w: emby user_id is required", domain.ErrInvalidArgument)
	}
	path := "/Users/" + url.PathEscape(userID) + "/Items"
	byID := make(map[string]Item)
	order := make([]string, 0)

	for _, libID := range libraryIDs {
		params := url.Values{}
		params.Set("ParentId", libID)
		params.Set("IncludeItemTypes", "Movie,Episode")
		params.Set("Recursive", "true")
		params.Set("Filters", "IsPlayed")
		params.Set("Fields", snapshotItemFields)
		params.Set("SortBy", "SortName")
		params.Set("SortOrder", "Ascending")

		items, err := c.listAllPages(ctx, path, serverID, params)
		if err != nil {
			return nil, err
		}
		for _, item := range items {
			if item.Type != "Movie" && item.Type != "Episode" {
				continue
			}
			if _, exists := byID[item.ID]; !exists {
				order = append(order, item.ID)
			}
			byID[item.ID] = item
		}
	}

	out := make([]Item, 0, len(order))
	for _, id := range order {
		out = append(out, byID[id])
	}
	return out, nil
}

type itemsPageResponse struct {
	Items            []Item `json:"Items"`
	TotalRecordCount int    `json:"TotalRecordCount"`
}

func (c *Client) listAllPages(ctx context.Context, path, expectedServerID string, baseParams url.Values) ([]Item, error) {
	var (
		out    []Item
		seen   = make(map[string]struct{})
		total  = -1
		offset = 0
	)

	for pageNum := 0; pageNum < maxPagesPerQuery; pageNum++ {
		params := url.Values{}
		for k, vs := range baseParams {
			for _, v := range vs {
				params.Add(k, v)
			}
		}
		params.Set("StartIndex", strconv.Itoa(offset))
		params.Set("Limit", strconv.Itoa(defaultPageSize))
		params.Set("EnableTotalRecordCount", "true")

		var page itemsPageResponse
		if err := c.getJSON(ctx, path, params, &page); err != nil {
			return nil, err
		}
		if page.TotalRecordCount < 0 {
			return nil, fmt.Errorf("emby returned negative TotalRecordCount")
		}
		if total < 0 {
			total = page.TotalRecordCount
		} else if page.TotalRecordCount != total {
			return nil, fmt.Errorf("emby TotalRecordCount changed mid-scan (%d -> %d)", total, page.TotalRecordCount)
		}
		if len(page.Items) > defaultPageSize {
			return nil, fmt.Errorf("emby returned %d items exceeding limit %d", len(page.Items), defaultPageSize)
		}

		for _, item := range page.Items {
			if item.ID == "" {
				return nil, fmt.Errorf("emby returned item with empty Id")
			}
			if expectedServerID != "" && item.ServerID != "" && item.ServerID != expectedServerID {
				return nil, fmt.Errorf("emby item %q belongs to unexpected server %q", item.ID, item.ServerID)
			}
			if _, dup := seen[item.ID]; dup {
				return nil, fmt.Errorf("emby returned duplicate item %q during scan", item.ID)
			}
			seen[item.ID] = struct{}{}
			out = append(out, item)
		}

		offset += len(page.Items)
		if offset >= total {
			return out, nil
		}
		if len(page.Items) == 0 {
			return nil, fmt.Errorf("emby pagination ended early at %d/%d", offset, total)
		}
	}
	return nil, fmt.Errorf("emby pagination exceeded max page limit (%d)", maxPagesPerQuery)
}

func (c *Client) getJSON(ctx context.Context, path string, query url.Values, dst any) error {
	target := c.baseURL + path
	if len(query) > 0 {
		target += "?" + query.Encode()
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, target, nil)
	if err != nil {
		return fmt.Errorf("build emby request: %w", err)
	}
	req.Header.Set("X-Emby-Token", c.apiKey)
	req.Header.Set("Accept", "application/json")

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return fmt.Errorf("emby request failed: %w", err)
	}
	defer func() { _ = resp.Body.Close() }()

	if resp.StatusCode >= 300 && resp.StatusCode < 400 {
		return fmt.Errorf("emby unexpected redirect (HTTP %d)", resp.StatusCode)
	}

	raw, err := io.ReadAll(io.LimitReader(resp.Body, maxResponseBytes+1))
	if err != nil {
		return fmt.Errorf("read emby response: %w", err)
	}
	if len(raw) > maxResponseBytes {
		return fmt.Errorf("emby response exceeded %d bytes", maxResponseBytes)
	}

	if resp.StatusCode != http.StatusOK {
		apiErr := &APIError{
			StatusCode: resp.StatusCode,
			Message:    http.StatusText(resp.StatusCode),
		}
		if resp.StatusCode == http.StatusTooManyRequests {
			apiErr.RetryAfter = parseRetryAfter(resp.Header.Get("Retry-After"))
		}
		return apiErr
	}

	if err := json.Unmarshal(raw, dst); err != nil {
		return fmt.Errorf("decode emby JSON: %w", err)
	}
	return nil
}

func parseRetryAfter(raw string) time.Duration {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return 60 * time.Second
	}
	if secs, err := strconv.Atoi(raw); err == nil && secs > 0 {
		return time.Duration(secs) * time.Second
	}
	if t, err := http.ParseTime(raw); err == nil {
		if d := time.Until(t); d > 0 {
			return d
		}
	}
	return 60 * time.Second
}
