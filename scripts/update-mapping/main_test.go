package main

import (
	"strings"
	"testing"
)

func TestMergeWikidataAndFribb(t *testing.T) {
	wikidata := `{
	  "results": {
	    "bindings": [
	      {"bgm": {"value": "100"}, "tv": {"value": "1429"}, "mal": {"value": "16498"}},
	      {"bgm": {"value": "200"}, "mal": {"value": "52991"}},
	      {"bgm": {"value": "300"}, "anidb": {"value": "9999"}},
	      {"bgm": {"value": "400"}, "anilist": {"value": "8888"}},
	      {"bgm": {"value": "500"}, "tv": {"value": "10"}, "movie": {"value": "20"}}
	    ]
	  }
	}`

	fribb := `[
	  {"type": "TV", "mal_id": 52991, "themoviedb_id": {"tv": 209867}},
	  {"type": "MOVIE", "anidb_id": 9999, "themoviedb_id": {"movie": [129]}},
	  {"type": "TV", "anilist_id": 8888, "themoviedb_id": 77777}
	]`

	tsv, stats, err := Merge([]byte(wikidata), []byte(fribb))
	if err != nil {
		t.Fatalf("Merge failed: %v", err)
	}

	want := strings.Join([]string{
		"100\ttv/1429",
		"200\ttv/209867",
		"300\tmovie/129",
		"400\ttv/77777",
	}, "\n") + "\n"

	if tsv != want {
		t.Fatalf("TSV mismatch:\ngot:\n%s\nwant:\n%s", tsv, want)
	}
	if stats.WikidataDirect != 1 || stats.FribbBridged != 3 || stats.AmbiguousDrop != 1 || stats.Total != 4 {
		t.Fatalf("unexpected stats: %+v", stats)
	}
}
