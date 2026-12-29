package bangumi_test

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/bangumi"
	"github.com/ogas1024/anitrace/internal/domain"
)

func TestClientUserAgentAndWrites(t *testing.T) {
	t.Parallel()

	var capturedUA, capturedAuth string
	var collectionBody map[string]any
	var episodeBody map[string]any
	var batchBody map[string]any

	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		capturedUA = r.Header.Get("User-Agent")
		capturedAuth = r.Header.Get("Authorization")
		body, _ := io.ReadAll(r.Body)

		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/v0/me":
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"id":42,"username":"ogas","nickname":"Ogas"}`))
		case r.Method == http.MethodPost && r.URL.Path == "/v0/users/-/collections/12345":
			_ = json.Unmarshal(body, &collectionBody)
			w.WriteHeader(http.StatusAccepted)
		case r.Method == http.MethodPut && r.URL.Path == "/v0/users/-/collections/-/episodes/999":
			_ = json.Unmarshal(body, &episodeBody)
			w.WriteHeader(http.StatusNoContent)
		case r.Method == http.MethodPatch && r.URL.Path == "/v0/users/-/collections/12345/episodes":
			_ = json.Unmarshal(body, &batchBody)
			w.WriteHeader(http.StatusNoContent)
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer ts.Close()

	client, err := bangumi.NewClient(bangumi.Options{
		BaseURL:    ts.URL,
		Token:      "secret-bgm-token",
		HTTPClient: ts.Client(),
	})
	if err != nil {
		t.Fatalf("NewClient() error = %v", err)
	}

	ctx := context.Background()
	me, err := client.GetMe(ctx)
	if err != nil {
		t.Fatalf("GetMe() error = %v", err)
	}
	if me.ID != 42 || me.Username != "ogas" {
		t.Fatalf("unexpected GetMe result: %+v", me)
	}
	if !strings.Contains(capturedUA, "ogas1024/AniTrace") {
		t.Fatalf("expected compliant User-Agent, got %q", capturedUA)
	}
	if capturedAuth != "Bearer secret-bgm-token" {
		t.Fatalf("expected Bearer auth header, got %q", capturedAuth)
	}

	// UpsertCollection must ONLY send {"type": 2} — never rate, comment, tags, or private.
	if err := client.UpsertCollection(ctx, 12345, domain.StatusCompleted); err != nil {
		t.Fatalf("UpsertCollection() error = %v", err)
	}
	if len(collectionBody) != 1 || collectionBody["type"] != float64(2) {
		t.Fatalf("UpsertCollection payload = %+v, want only {type:2}", collectionBody)
	}

	// UpdateEpisode sends {"type": 2} for completed (distinct from collection enum!).
	if err := client.UpdateEpisode(ctx, 999, domain.EpisodeCompleted); err != nil {
		t.Fatalf("UpdateEpisode() error = %v", err)
	}
	if len(episodeBody) != 1 || episodeBody["type"] != float64(2) {
		t.Fatalf("UpdateEpisode payload = %+v, want only {type:2}", episodeBody)
	}

	// BatchUpdateEpisodes sends {"episode_id":[101,102],"type":2}.
	if err := client.BatchUpdateEpisodes(ctx, 12345, []int64{101, 102}, domain.EpisodeCompleted); err != nil {
		t.Fatalf("BatchUpdateEpisodes() error = %v", err)
	}
	if batchBody["type"] != float64(2) {
		t.Fatalf("BatchUpdateEpisodes payload = %+v", batchBody)
	}
}

func TestClientSearchAnd429RetryAfter(t *testing.T) {
	t.Parallel()

	searchCalls := 0
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodPost && r.URL.Path == "/v0/search/subjects":
			searchCalls++
			if r.URL.Query().Get("limit") != "20" {
				t.Errorf("expected limit=20, got %q", r.URL.Query().Get("limit"))
			}
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"total":1,"limit":20,"offset":0,"data":[{"id":400602,"type":2,"name":"葬送のフリーレン","name_cn":"葬送的芙莉莲","date":"2023-09-29","eps":28,"rating":{"score":8.5,"rank":12}}]}`))
		case r.Method == http.MethodGet && r.URL.Path == "/v0/me":
			w.Header().Set("Retry-After", "45")
			w.WriteHeader(http.StatusTooManyRequests)
			_, _ = w.Write([]byte(`{"title":"Too Many Requests","description":"slow down"}`))
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer ts.Close()

	client, err := bangumi.NewClient(bangumi.Options{
		BaseURL:    ts.URL,
		HTTPClient: ts.Client(),
	})
	if err != nil {
		t.Fatalf("NewClient() error = %v", err)
	}

	ctx := context.Background()
	page, err := client.SearchAnime(ctx, "芙莉莲", 50, 0) // caller asks 50, client caps to 20
	if err != nil {
		t.Fatalf("SearchAnime() error = %v", err)
	}
	if searchCalls != 1 {
		t.Fatalf("expected exactly 1 upstream POST, got %d", searchCalls)
	}
	if page.Total != 1 || len(page.Data) != 1 || page.Data[0].ID != 400602 {
		t.Fatalf("unexpected search page: %+v", page)
	}

	_, err = client.GetMe(ctx)
	apiErr, ok := bangumi.IsAPIError(err)
	if !ok || !apiErr.IsRateLimited() {
		t.Fatalf("expected 429 APIError, got %v", err)
	}
	if apiErr.RetryAfter != 45*time.Second {
		t.Fatalf("RetryAfter = %s, want 45s", apiErr.RetryAfter)
	}
}
