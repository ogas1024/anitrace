package cli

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

	"github.com/ogas1024/anitrace/internal/domain"
)

// APIError represents a structured HTTP error returned by the remote AniTrace server.
type APIError struct {
	StatusCode int
	Title      string
	Detail     string
}

func (e *APIError) Error() string {
	switch {
	case e.Detail != "" && e.Title != "":
		return fmt.Sprintf("HTTP %d %s: %s", e.StatusCode, e.Title, e.Detail)
	case e.Detail != "":
		return fmt.Sprintf("HTTP %d: %s", e.StatusCode, e.Detail)
	case e.Title != "":
		return fmt.Sprintf("HTTP %d: %s", e.StatusCode, e.Title)
	default:
		return fmt.Sprintf("HTTP %d", e.StatusCode)
	}
}

// Client talks to a remote AniTrace server using a Bearer API token.
type Client struct {
	baseURL    string
	token      string
	httpClient *http.Client
}

// NewClient validates baseURL and token and builds a remote AniTrace HTTP client.
func NewClient(baseURL, token string, httpClient *http.Client) (*Client, error) {
	trimmedURL := strings.TrimSpace(baseURL)
	if trimmedURL == "" {
		return nil, errors.New("AniTrace server URL is required (set ANITRACE_URL or --url)")
	}
	u, err := url.Parse(trimmedURL)
	if err != nil || u.Host == "" || (u.Scheme != "http" && u.Scheme != "https") {
		return nil, fmt.Errorf("invalid AniTrace URL %q (must start with http:// or https://)", trimmedURL)
	}
	trimmedToken := strings.TrimSpace(token)
	if trimmedToken == "" {
		return nil, errors.New("API token is required (set ANITRACE_TOKEN or --token)")
	}
	if httpClient == nil {
		httpClient = &http.Client{Timeout: 30 * time.Second}
	}
	return &Client{
		baseURL:    strings.TrimRight(trimmedURL, "/"),
		token:      trimmedToken,
		httpClient: httpClient,
	}, nil
}

// ListWorksQuery filters /api/v1/works.
type ListWorksQuery struct {
	Status      string
	MediaStatus string
	Query       string
	Page        int
	PageSize    int
}

func (c *Client) ListWorks(ctx context.Context, q ListWorksQuery) (domain.WorkListPage, error) {
	params := url.Values{}
	if strings.TrimSpace(q.Status) != "" {
		params.Set("status", strings.TrimSpace(q.Status))
	}
	if strings.TrimSpace(q.MediaStatus) != "" {
		params.Set("media_status", strings.TrimSpace(q.MediaStatus))
	}
	if strings.TrimSpace(q.Query) != "" {
		params.Set("q", strings.TrimSpace(q.Query))
	}
	if q.Page > 0 {
		params.Set("page", strconv.Itoa(q.Page))
	}
	if q.PageSize > 0 {
		params.Set("page_size", strconv.Itoa(q.PageSize))
	}
	var out domain.WorkListPage
	err := c.doJSON(ctx, http.MethodGet, "/api/v1/works", params, nil, &out)
	return out, err
}

func (c *Client) GetWorkDetail(ctx context.Context, workID string, refreshEpisodes bool) (domain.WorkDetail, error) {
	params := url.Values{}
	if refreshEpisodes {
		params.Set("refresh_episodes", "true")
	}
	var out domain.WorkDetail
	err := c.doJSON(ctx, http.MethodGet, "/api/v1/works/"+url.PathEscape(workID), params, nil, &out)
	return out, err
}

func (c *Client) SetWorkStatus(ctx context.Context, workID string, status domain.CollectionStatus) (domain.Work, error) {
	var out domain.Work
	body := map[string]string{"status": string(status)}
	err := c.doJSON(ctx, http.MethodPut, "/api/v1/works/"+url.PathEscape(workID)+"/status", nil, body, &out)
	return out, err
}

func (c *Client) GetWorkResource(ctx context.Context, workID string) (domain.ResourceNote, error) {
	var out domain.ResourceNote
	err := c.doJSON(ctx, http.MethodGet, "/api/v1/works/"+url.PathEscape(workID)+"/resource", nil, nil, &out)
	return out, err
}

// ReplaceResourcePayload mirrors PUT /api/v1/works/{id}/resource.
type ReplaceResourcePayload struct {
	SourceURL   *string              `json:"source_url"`
	SourceTitle *string              `json:"source_title,omitempty"`
	Tags        *domain.ResourceTags `json:"tags,omitempty"`
	Note        string               `json:"note"`
}

func (c *Client) ReplaceWorkResource(ctx context.Context, workID string, payload ReplaceResourcePayload) (domain.ResourceNote, error) {
	var out domain.ResourceNote
	err := c.doJSON(ctx, http.MethodPut, "/api/v1/works/"+url.PathEscape(workID)+"/resource", nil, payload, &out)
	return out, err
}

func (c *Client) InspectResource(ctx context.Context, sourceURL, title *string) (domain.ResourceInspection, error) {
	body := map[string]*string{}
	if sourceURL != nil {
		body["source_url"] = sourceURL
	}
	if title != nil {
		body["title"] = title
	}
	var out domain.ResourceInspection
	err := c.doJSON(ctx, http.MethodPost, "/api/v1/resources/inspect", nil, body, &out)
	return out, err
}

func (c *Client) ListFootprints(ctx context.Context, year, month int, workID string) (domain.FootprintTimeline, error) {
	params := url.Values{}
	if year > 0 {
		params.Set("year", strconv.Itoa(year))
	}
	if month > 0 {
		params.Set("month", strconv.Itoa(month))
	}
	if strings.TrimSpace(workID) != "" {
		params.Set("work_id", strings.TrimSpace(workID))
	}
	var out domain.FootprintTimeline
	err := c.doJSON(ctx, http.MethodGet, "/api/v1/footprints", params, nil, &out)
	return out, err
}

func (c *Client) GetBangumiStatus(ctx context.Context) (domain.BangumiConfigStatus, error) {
	var out domain.BangumiConfigStatus
	err := c.doJSON(ctx, http.MethodGet, "/api/v1/integrations/bangumi", nil, nil, &out)
	return out, err
}

func (c *Client) GetEmbyStatus(ctx context.Context) (domain.EmbyConfigStatus, error) {
	var out domain.EmbyConfigStatus
	err := c.doJSON(ctx, http.MethodGet, "/api/v1/integrations/emby", nil, nil, &out)
	return out, err
}

func (c *Client) TriggerBangumiSync(ctx context.Context) (domain.JobInfo, error) {
	var out domain.JobInfo
	err := c.doJSON(ctx, http.MethodPost, "/api/v1/integrations/bangumi/sync", nil, nil, &out)
	return out, err
}

func (c *Client) TriggerEmbySync(ctx context.Context) (domain.JobInfo, error) {
	var out domain.JobInfo
	err := c.doJSON(ctx, http.MethodPost, "/api/v1/integrations/emby/sync", nil, nil, &out)
	return out, err
}

func (c *Client) TriggerEmbyWatchPoll(ctx context.Context) (domain.JobInfo, error) {
	var out domain.JobInfo
	err := c.doJSON(ctx, http.MethodPost, "/api/v1/integrations/emby/watch-poll", nil, nil, &out)
	return out, err
}

func (c *Client) ExportBackup(ctx context.Context) (domain.BackupDocument, error) {
	var out domain.BackupDocument
	err := c.doJSON(ctx, http.MethodGet, "/api/v1/backup/export", nil, nil, &out)
	return out, err
}

func (c *Client) doJSON(ctx context.Context, method, path string, query url.Values, reqBody, dst any) error {
	fullURL := c.baseURL + path
	if len(query) > 0 {
		fullURL += "?" + query.Encode()
	}

	var bodyReader io.Reader
	if reqBody != nil {
		raw, err := json.Marshal(reqBody)
		if err != nil {
			return fmt.Errorf("encode request: %w", err)
		}
		bodyReader = bytes.NewReader(raw)
	}

	req, err := http.NewRequestWithContext(ctx, method, fullURL, bodyReader)
	if err != nil {
		return fmt.Errorf("build request: %w", err)
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	req.Header.Set("Accept", "application/json")
	if reqBody != nil {
		req.Header.Set("Content-Type", "application/json")
	}

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return fmt.Errorf("request %s %s: %w", method, path, err)
	}
	defer func() { _ = resp.Body.Close() }()

	rawResp, err := io.ReadAll(io.LimitReader(resp.Body, 64*1024*1024))
	if err != nil {
		return fmt.Errorf("read response %s %s: %w", method, path, err)
	}

	if resp.StatusCode >= 400 {
		apiErr := &APIError{StatusCode: resp.StatusCode}
		var prob struct {
			Title  string `json:"title"`
			Detail string `json:"detail"`
			Error  string `json:"error"`
		}
		if err := json.Unmarshal(rawResp, &prob); err == nil {
			apiErr.Title = prob.Title
			apiErr.Detail = prob.Detail
			if apiErr.Detail == "" {
				apiErr.Detail = prob.Error
			}
		}
		if apiErr.Detail == "" && apiErr.Title == "" {
			apiErr.Detail = strings.TrimSpace(string(rawResp))
		}
		return apiErr
	}

	if dst != nil && len(rawResp) > 0 {
		if err := json.Unmarshal(rawResp, dst); err != nil {
			return fmt.Errorf("decode response %s %s: %w", method, path, err)
		}
	}
	return nil
}
