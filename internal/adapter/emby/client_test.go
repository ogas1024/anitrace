package emby

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestNormalizeBaseURL(t *testing.T) {
	tests := []struct {
		raw     string
		want    string
		wantErr bool
	}{
		{raw: "http://emby:8096", want: "http://emby:8096/emby"},
		{raw: "http://emby:8096/", want: "http://emby:8096/emby"},
		{raw: "https://media.local/emby/", want: "https://media.local/emby"},
		{raw: "http://user:pass@emby:8096", wantErr: true},
		{raw: "ftp://emby:8096", wantErr: true},
		{raw: "", wantErr: true},
	}
	for _, tc := range tests {
		got, err := NormalizeBaseURL(tc.raw)
		if tc.wantErr {
			if err == nil {
				t.Errorf("NormalizeBaseURL(%q) expected error, got %q", tc.raw, got)
			}
			continue
		}
		if err != nil {
			t.Errorf("NormalizeBaseURL(%q) error: %v", tc.raw, err)
			continue
		}
		if got != tc.want {
			t.Errorf("NormalizeBaseURL(%q) = %q, want %q", tc.raw, got, tc.want)
		}
	}
}

func TestItemIsActualAndTMDB(t *testing.T) {
	truth := true
	if (Item{Type: "Episode", LocationType: "FileSystem", IsVirtualItem: &truth}).IsActual() {
		t.Fatal("explicit IsVirtualItem=true must not be actual")
	}
	if (Item{Type: "Episode", LocationType: "Virtual"}).IsActual() {
		t.Fatal("LocationType=Virtual must not be actual")
	}
	if !(Item{Type: "Episode", LocationType: "Remote"}).IsActual() {
		t.Fatal("LocationType=Remote (STRM) must be actual")
	}
	if !(Item{
		ID:   "ep-1",
		Type: "Episode",
		MediaSources: []MediaSource{
			{Type: "Default", ID: "src-1", Protocol: "Http", ItemID: "ep-1"},
		},
	}).IsActual() {
		t.Fatal("Default Http MediaSource must be actual")
	}
	if (Item{
		ID:   "ep-2",
		Type: "Episode",
		MediaSources: []MediaSource{
			{Type: "Placeholder", ID: "src-2", Protocol: "File"},
		},
	}).IsActual() {
		t.Fatal("Placeholder-only MediaSources must not be actual")
	}

	item := Item{ProviderIDs: map[string]string{"Tmdb": "1429"}}
	if got := item.TMDBID(); got != "1429" {
		t.Fatalf("TMDBID() = %q, want 1429", got)
	}
}

func TestClientReadOnlyProtocol(t *testing.T) {
	const token = "secret-emby-key"
	const serverID = "srv-1"

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Emby-Token") != token {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		if r.URL.Query().Get("api_key") != "" {
			t.Errorf("API key must never be sent in query string")
		}
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/emby/System/Info":
			_ = json.NewEncoder(w).Encode(ServerInfo{ID: serverID, ServerName: "Home Emby", Version: "4.8"})
		case "/emby/Library/MediaFolders":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"Items":            []LibraryFolder{{ID: "lib-anime", Name: "Anime", CollectionType: "tvshows"}},
				"TotalRecordCount": 1,
			})
		case "/emby/Users":
			_ = json.NewEncoder(w).Encode([]User{{ID: "u-1", Name: "Ogas"}})
		case "/emby/Items":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"Items": []map[string]any{
					{
						"Id": "ser-1", "Name": "Frieren", "Type": "Series", "ServerId": serverID,
						"ProviderIds": map[string]string{"Tmdb": "209867"},
						"Path":        "/media/should-be-ignored",
					},
				},
				"TotalRecordCount": 1,
			})
		case "/emby/Users/u-1/Items":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"Items": []map[string]any{
					{
						"Id": "ep-1", "Name": "Ep 1", "Type": "Episode", "ServerId": serverID,
						"SeriesId": "ser-1", "SeasonId": "sea-1", "IndexNumber": 1, "ParentIndexNumber": 1,
						"LocationType": "Remote",
						"UserData":     map[string]any{"Played": true, "LastPlayedDate": "2026-05-01T12:00:00Z"},
					},
				},
				"TotalRecordCount": 1,
			})
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	client, err := NewClient(Options{BaseURL: srv.URL, APIKey: token})
	if err != nil {
		t.Fatalf("NewClient: %v", err)
	}

	ctx := context.Background()
	info, err := client.GetServerInfo(ctx)
	if err != nil || info.ID != serverID {
		t.Fatalf("GetServerInfo = %+v, %v", info, err)
	}
	libs, err := client.ListLibraries(ctx)
	if err != nil || len(libs) != 1 || libs[0].ID != "lib-anime" {
		t.Fatalf("ListLibraries = %+v, %v", libs, err)
	}
	users, err := client.ListUsers(ctx)
	if err != nil || len(users) != 1 || users[0].ID != "u-1" {
		t.Fatalf("ListUsers = %+v, %v", users, err)
	}
	snap, err := client.ListLibrarySnapshot(ctx, serverID, []string{"lib-anime"})
	if err != nil || len(snap) != 1 || snap[0].TMDBID() != "209867" {
		t.Fatalf("ListLibrarySnapshot = %+v, %v", snap, err)
	}
	played, err := client.ListUserPlayedItems(ctx, serverID, "u-1", []string{"lib-anime"})
	if err != nil || len(played) != 1 || played[0].UserData == nil || !played[0].UserData.Played {
		t.Fatalf("ListUserPlayedItems = %+v, %v", played, err)
	}
}
