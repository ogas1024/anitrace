package tmdb

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestClientSearchMultiAndValidate(t *testing.T) {
	const jwtToken = "header.payload.signature"

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+jwtToken {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/3/configuration":
			_ = json.NewEncoder(w).Encode(map[string]any{"images": map[string]any{}})
		case "/3/search/multi":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"page":        1,
				"total_pages": 1,
				"results": []map[string]any{
					{
						"media_type":     "tv",
						"id":             209867,
						"name":           "葬送的芙莉莲",
						"original_name":  "葬送のフリーレン",
						"first_air_date": "2023-09-29",
					},
					{
						"media_type": "person",
						"id":         99,
						"name":       "Ignored Person",
					},
				},
			})
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	client, err := NewClient(Options{
		BaseURL:         srv.URL,
		APIKey:          jwtToken,
		AllowPrivateIPs: true,
	})
	if err != nil {
		t.Fatalf("NewClient: %v", err)
	}

	ctx := context.Background()
	if err := client.Validate(ctx); err != nil {
		t.Fatalf("Validate: %v", err)
	}
	page, err := client.SearchMulti(ctx, "葬送的芙莉莲")
	if err != nil {
		t.Fatalf("SearchMulti: %v", err)
	}
	if len(page.Results) != 1 || page.Results[0].ID != 209867 || page.Results[0].MediaType != "tv" {
		t.Fatalf("unexpected search results: %+v", page.Results)
	}
}
