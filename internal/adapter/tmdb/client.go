package tmdb

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/proxyhttp"
	"github.com/ogas1024/anitrace/internal/domain"
)

const (
	DefaultBaseURL   = "https://api.themoviedb.org"
	defaultTimeout   = 10 * time.Second
	maxResponseBytes = 2 * 1024 * 1024
)

// APIError captures non-200 HTTP responses from TMDB v3.
type APIError struct {
	StatusCode int
	Message    string
}

func (e *APIError) Error() string {
	if e.Message != "" {
		return fmt.Sprintf("tmdb API error (HTTP %d): %s", e.StatusCode, e.Message)
	}
	return fmt.Sprintf("tmdb API error (HTTP %d)", e.StatusCode)
}

func (e *APIError) IsUnauthorized() bool {
	return e.StatusCode == http.StatusUnauthorized || e.StatusCode == http.StatusForbidden
}

// IsAPIError extracts an *APIError from err if present.
func IsAPIError(err error) (*APIError, bool) {
	var apiErr *APIError
	if errors.As(err, &apiErr) {
		return apiErr, true
	}
	return nil, false
}

// SearchResult is a normalized movie/tv search candidate from TMDB /3/search/multi.
type SearchResult struct {
	MediaType     string // "movie" or "tv"
	ID            int64
	Title         string
	OriginalTitle string
	Date          string // YYYY-MM-DD (release_date or first_air_date)
}

// SearchPage is a single page returned by TMDB /3/search/multi.
type SearchPage struct {
	Page       int
	TotalPages int
	Results    []SearchResult
}

// Options configures the optional TMDB v3 client.
type Options struct {
	BaseURL         string
	APIKey          string // Either TMDB v3 API key or Read Access Token (JWT)
	Proxy           domain.OutboundProxyConfig
	Timeout         time.Duration
	AllowPrivateIPs bool // Only for tests
	HTTPClient      *http.Client
}

// Client calls the optional TMDB v3 API using the configured TMDB outbound proxy toggle.
type Client struct {
	baseURL    string
	apiKey     string
	useBearer  bool
	httpClient *http.Client
}

// NewClient creates a TMDB v3 client honoring proxy.UseForTMDB.
func NewClient(opts Options) (*Client, error) {
	apiKey := strings.TrimSpace(opts.APIKey)
	if apiKey == "" {
		return nil, fmt.Errorf("%w: tmdb API key is required", domain.ErrInvalidArgument)
	}
	baseURL := strings.TrimRight(strings.TrimSpace(opts.BaseURL), "/")
	if baseURL == "" {
		baseURL = DefaultBaseURL
	}

	httpClient := opts.HTTPClient
	if httpClient == nil {
		timeout := opts.Timeout
		if timeout <= 0 {
			timeout = defaultTimeout
		}
		var err error
		httpClient, err = proxyhttp.BuildClient(opts.Proxy, proxyhttp.ServiceTMDB, proxyhttp.Options{
			Timeout:         timeout,
			AllowPrivateIPs: opts.AllowPrivateIPs,
		})
		if err != nil {
			return nil, fmt.Errorf("build tmdb http client: %w", err)
		}
	}

	// TMDB v4/v3 Read Access Tokens are JWTs (3 dot-separated segments); classic v3 keys are hex strings.
	useBearer := strings.Count(apiKey, ".") == 2

	return &Client{
		baseURL:    baseURL,
		apiKey:     apiKey,
		useBearer:  useBearer,
		httpClient: httpClient,
	}, nil
}

// Validate verifies the TMDB credential against GET /3/configuration.
func (c *Client) Validate(ctx context.Context) error {
	var resp map[string]any
	return c.getJSON(ctx, "/3/configuration", nil, &resp)
}

// SearchMulti searches movies and TV shows via GET /3/search/multi.
func (c *Client) SearchMulti(ctx context.Context, query string) (SearchPage, error) {
	q := strings.TrimSpace(query)
	if q == "" {
		return SearchPage{}, fmt.Errorf("%w: tmdb query is required", domain.ErrInvalidArgument)
	}
	params := url.Values{}
	params.Set("query", q)
	params.Set("language", "zh-CN")
	params.Set("page", "1")

	var raw struct {
		Page       int `json:"page"`
		TotalPages int `json:"total_pages"`
		Results    []struct {
			MediaType     string `json:"media_type"`
			ID            int64  `json:"id"`
			Title         string `json:"title"`
			OriginalTitle string `json:"original_title"`
			Name          string `json:"name"`
			OriginalName  string `json:"original_name"`
			ReleaseDate   string `json:"release_date"`
			FirstAirDate  string `json:"first_air_date"`
		} `json:"results"`
	}
	if err := c.getJSON(ctx, "/3/search/multi", params, &raw); err != nil {
		return SearchPage{}, err
	}

	results := make([]SearchResult, 0, len(raw.Results))
	for _, r := range raw.Results {
		if r.ID <= 0 {
			continue
		}
		switch r.MediaType {
		case "movie":
			results = append(results, SearchResult{
				MediaType:     "movie",
				ID:            r.ID,
				Title:         strings.TrimSpace(r.Title),
				OriginalTitle: strings.TrimSpace(r.OriginalTitle),
				Date:          strings.TrimSpace(r.ReleaseDate),
			})
		case "tv":
			results = append(results, SearchResult{
				MediaType:     "tv",
				ID:            r.ID,
				Title:         strings.TrimSpace(r.Name),
				OriginalTitle: strings.TrimSpace(r.OriginalName),
				Date:          strings.TrimSpace(r.FirstAirDate),
			})
		}
	}

	return SearchPage{
		Page:       raw.Page,
		TotalPages: raw.TotalPages,
		Results:    results,
	}, nil
}

func (c *Client) getJSON(ctx context.Context, path string, query url.Values, dst any) error {
	params := url.Values{}
	for k, vs := range query {
		for _, v := range vs {
			params.Add(k, v)
		}
	}
	if !c.useBearer {
		params.Set("api_key", c.apiKey)
	}
	target := c.baseURL + path
	if len(params) > 0 {
		target += "?" + params.Encode()
	}

	req, err := http.NewRequestWithContext(ctx, http.MethodGet, target, nil)
	if err != nil {
		return fmt.Errorf("build tmdb request: %w", err)
	}
	req.Header.Set("Accept", "application/json")
	if c.useBearer {
		req.Header.Set("Authorization", "Bearer "+c.apiKey)
	}

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return fmt.Errorf("tmdb request failed: %w", err)
	}
	defer func() { _ = resp.Body.Close() }()

	raw, err := io.ReadAll(io.LimitReader(resp.Body, maxResponseBytes+1))
	if err != nil {
		return fmt.Errorf("read tmdb response: %w", err)
	}
	if len(raw) > maxResponseBytes {
		return fmt.Errorf("tmdb response exceeded %d bytes", maxResponseBytes)
	}

	if resp.StatusCode != http.StatusOK {
		return &APIError{
			StatusCode: resp.StatusCode,
			Message:    http.StatusText(resp.StatusCode),
		}
	}

	if err := json.Unmarshal(raw, dst); err != nil {
		return fmt.Errorf("decode tmdb JSON: %w", err)
	}
	return nil
}
