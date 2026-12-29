package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	defaultOutPath = "internal/mapping/data/tmdb_mapping.tsv"
	fribbURL       = "https://raw.githubusercontent.com/Fribb/anime-lists/master/anime-list-full.json"
	wikidataURL    = "https://query.wikidata.org/sparql"
	userAgent      = "AniTrace mapping refresh (https://github.com/ogas1024/anitrace)"
	maxFetchBytes  = 64 * 1024 * 1024
)

const wikidataSPARQL = `SELECT DISTINCT ?bgm ?movie ?tv ?mal ?anidb ?anilist WHERE {
  ?item wdt:P5732 ?bgm .
  OPTIONAL { ?item wdt:P4947 ?movie . }
  OPTIONAL { ?item wdt:P4983 ?tv . }
  OPTIONAL { ?item wdt:P4086 ?mal . }
  OPTIONAL { ?item wdt:P5646 ?anidb . }
  OPTIONAL { ?item wdt:P8729 ?anilist . }
}`

var positiveIntRe = regexp.MustCompile(`^[1-9][0-9]*$`)

// Stats reports how many entries were generated from direct Wikidata vs Fribb bridges.
type Stats struct {
	WikidataDirect int
	FribbBridged   int
	AmbiguousDrop  int
	Total          int
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintf(os.Stderr, "update-mapping: %v\n", err)
		os.Exit(1)
	}
}

func run(args []string) error {
	fs := flag.NewFlagSet("update-mapping", flag.ContinueOnError)
	outPath := fs.String("out", defaultOutPath, "output TSV path")
	wikidataFile := fs.String("wikidata-file", "", "optional local Wikidata SPARQL JSON file")
	fribbFile := fs.String("fribb-file", "", "optional local Fribb anime-list-full.json file")
	if err := fs.Parse(args); err != nil {
		return err
	}

	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()

	var (
		wikidataJSON []byte
		fribbJSON    []byte
		err          error
	)

	if *wikidataFile != "" {
		wikidataJSON, err = os.ReadFile(*wikidataFile)
	} else {
		q := url.Values{}
		q.Set("query", wikidataSPARQL)
		q.Set("format", "json")
		wikidataJSON, err = fetchURL(ctx, wikidataURL+"?"+q.Encode())
	}
	if err != nil {
		return fmt.Errorf("load wikidata: %w", err)
	}

	if *fribbFile != "" {
		fribbJSON, err = os.ReadFile(*fribbFile)
	} else {
		fribbJSON, err = fetchURL(ctx, fribbURL)
	}
	if err != nil {
		return fmt.Errorf("load fribb anime-lists: %w", err)
	}

	tsv, stats, err := Merge(wikidataJSON, fribbJSON)
	if err != nil {
		return err
	}

	if err := os.MkdirAll(filepath.Dir(*outPath), 0o750); err != nil {
		return fmt.Errorf("create output directory: %w", err)
	}
	if err := os.WriteFile(*outPath, []byte(tsv), 0o600); err != nil {
		return fmt.Errorf("write output TSV: %w", err)
	}
	fmt.Printf("wrote %d mappings to %s (wikidata_direct=%d fribb_bridged=%d ambiguous_dropped=%d)\n",
		stats.Total, *outPath, stats.WikidataDirect, stats.FribbBridged, stats.AmbiguousDrop)
	return nil
}

func fetchURL(ctx context.Context, rawURL string) ([]byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", userAgent)
	req.Header.Set("Accept", "application/json")

	client := &http.Client{Timeout: 90 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer func() { _ = resp.Body.Close() }()

	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("HTTP %d from %s", resp.StatusCode, rawURL)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxFetchBytes))
	if err != nil {
		return nil, err
	}
	return data, nil
}

type wikidataDoc struct {
	Results struct {
		Bindings []map[string]struct {
			Value string `json:"value"`
		} `json:"bindings"`
	} `json:"results"`
}

type fribbEntry struct {
	Type         string          `json:"type"`
	AniDBID      json.RawMessage `json:"anidb_id"`
	MALID        json.RawMessage `json:"mal_id"`
	AniListID    json.RawMessage `json:"anilist_id"`
	TheMovieDBID json.RawMessage `json:"themoviedb_id"`
}

type fribbTMDBObject struct {
	TV    json.RawMessage `json:"tv"`
	Movie json.RawMessage `json:"movie"`
}

// Merge merges Wikidata SPARQL bindings and Fribb/anime-lists JSON into a deterministic sorted TSV.
// Direct Wikidata (P5732 -> P4947/P4983) mappings are preferred when unambiguous;
// missing subjects are bridged via MAL/AniDB/AniList IDs into Fribb/anime-lists when unambiguous.
func Merge(wikidataJSON, fribbJSON []byte) (string, Stats, error) {
	var wd wikidataDoc
	if err := json.Unmarshal(wikidataJSON, &wd); err != nil {
		return "", Stats{}, fmt.Errorf("parse wikidata JSON: %w", err)
	}

	var fribbRows []fribbEntry
	if len(strings.TrimSpace(string(fribbJSON))) > 0 {
		if err := json.Unmarshal(fribbJSON, &fribbRows); err != nil {
			return "", Stats{}, fmt.Errorf("parse fribb JSON: %w", err)
		}
	}

	// Build Fribb lookup maps: platform key -> set of canonical TMDB targets ("movie/ID" or "tv/ID").
	fribbByMAL := make(map[string]map[string]struct{})
	fribbByAniDB := make(map[string]map[string]struct{})
	fribbByAniList := make(map[string]map[string]struct{})

	addFribb := func(index map[string]map[string]struct{}, key string, targets []string) {
		if key == "" || len(targets) == 0 {
			return
		}
		set := index[key]
		if set == nil {
			set = make(map[string]struct{}, len(targets))
			index[key] = set
		}
		for _, t := range targets {
			set[t] = struct{}{}
		}
	}

	for _, row := range fribbRows {
		targets := extractFribbTargets(row.Type, row.TheMovieDBID)
		if len(targets) == 0 {
			continue
		}
		addFribb(fribbByMAL, parsePositiveIntRaw(row.MALID), targets)
		addFribb(fribbByAniDB, parsePositiveIntRaw(row.AniDBID), targets)
		addFribb(fribbByAniList, parsePositiveIntRaw(row.AniListID), targets)
	}

	directTargets := make(map[int64]map[string]struct{})
	bridgeTargets := make(map[int64]map[string]struct{})

	addSubjectTarget := func(m map[int64]map[string]struct{}, bgmID int64, target string) {
		set := m[bgmID]
		if set == nil {
			set = make(map[string]struct{}, 1)
			m[bgmID] = set
		}
		set[target] = struct{}{}
	}

	for _, row := range wd.Results.Bindings {
		bgmRaw := strings.TrimSpace(row["bgm"].Value)
		if !positiveIntRe.MatchString(bgmRaw) {
			continue
		}
		bgmID, err := strconv.ParseInt(bgmRaw, 10, 64)
		if err != nil || bgmID <= 0 {
			continue
		}

		if mv := strings.TrimSpace(row["movie"].Value); positiveIntRe.MatchString(mv) {
			addSubjectTarget(directTargets, bgmID, "movie/"+mv)
		}
		if tv := strings.TrimSpace(row["tv"].Value); positiveIntRe.MatchString(tv) {
			addSubjectTarget(directTargets, bgmID, "tv/"+tv)
		}

		if mal := strings.TrimSpace(row["mal"].Value); positiveIntRe.MatchString(mal) {
			for t := range fribbByMAL[mal] {
				addSubjectTarget(bridgeTargets, bgmID, t)
			}
		}
		if anidb := strings.TrimSpace(row["anidb"].Value); positiveIntRe.MatchString(anidb) {
			for t := range fribbByAniDB[anidb] {
				addSubjectTarget(bridgeTargets, bgmID, t)
			}
		}
		if al := strings.TrimSpace(row["anilist"].Value); positiveIntRe.MatchString(al) {
			for t := range fribbByAniList[al] {
				addSubjectTarget(bridgeTargets, bgmID, t)
			}
		}
	}

	allSubjects := make(map[int64]struct{}, len(directTargets)+len(bridgeTargets))
	for id := range directTargets {
		allSubjects[id] = struct{}{}
	}
	for id := range bridgeTargets {
		allSubjects[id] = struct{}{}
	}

	ids := make([]int64, 0, len(allSubjects))
	for id := range allSubjects {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })

	var (
		b     strings.Builder
		stats Stats
	)

	for _, id := range ids {
		if set := directTargets[id]; len(set) > 0 {
			if len(set) == 1 {
				for target := range set {
					fmt.Fprintf(&b, "%d\t%s\n", id, target)
					stats.WikidataDirect++
					stats.Total++
				}
			} else {
				stats.AmbiguousDrop++
			}
			continue
		}
		if set := bridgeTargets[id]; len(set) > 0 {
			if len(set) == 1 {
				for target := range set {
					fmt.Fprintf(&b, "%d\t%s\n", id, target)
					stats.FribbBridged++
					stats.Total++
				}
			} else {
				stats.AmbiguousDrop++
			}
		}
	}

	if stats.Total == 0 {
		return "", stats, fmt.Errorf("merged mapping is empty")
	}
	return b.String(), stats, nil
}

func extractFribbTargets(entryType string, raw json.RawMessage) []string {
	trimmed := strings.TrimSpace(string(raw))
	if trimmed == "" || trimmed == "null" {
		return nil
	}

	// Format 1: object {"tv": 123, "movie": [456]}
	if strings.HasPrefix(trimmed, "{") {
		var obj fribbTMDBObject
		if err := json.Unmarshal(raw, &obj); err != nil {
			return nil
		}
		var out []string
		if tvID := parsePositiveIntRaw(obj.TV); tvID != "" {
			out = append(out, "tv/"+tvID)
		}
		for _, mvID := range parsePositiveIntListRaw(obj.Movie) {
			out = append(out, "movie/"+mvID)
		}
		return out
	}

	// Format 2: scalar integer or numeric string (infer kind from entryType)
	id := parsePositiveIntRaw(raw)
	if id == "" {
		return nil
	}
	kind := "tv"
	if strings.EqualFold(strings.TrimSpace(entryType), "MOVIE") {
		kind = "movie"
	}
	return []string{kind + "/" + id}
}

func parsePositiveIntRaw(raw json.RawMessage) string {
	trimmed := strings.TrimSpace(string(raw))
	if trimmed == "" || trimmed == "null" {
		return ""
	}
	var n int64
	if err := json.Unmarshal(raw, &n); err == nil && n > 0 {
		return strconv.FormatInt(n, 10)
	}
	var s string
	if err := json.Unmarshal(raw, &s); err == nil {
		s = strings.TrimSpace(s)
		if positiveIntRe.MatchString(s) {
			return s
		}
	}
	return ""
}

func parsePositiveIntListRaw(raw json.RawMessage) []string {
	trimmed := strings.TrimSpace(string(raw))
	if trimmed == "" || trimmed == "null" {
		return nil
	}
	if single := parsePositiveIntRaw(raw); single != "" {
		return []string{single}
	}
	var items []json.RawMessage
	if err := json.Unmarshal(raw, &items); err != nil {
		return nil
	}
	out := make([]string, 0, len(items))
	for _, item := range items {
		if id := parsePositiveIntRaw(item); id != "" {
			out = append(out, id)
		}
	}
	return out
}
