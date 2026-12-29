package mapping

import (
	"bufio"
	_ "embed"
	"fmt"
	"io"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"sync"
)

//go:embed data/tmdb_mapping.tsv
var embeddedTSV string

var (
	numericIDRe = regexp.MustCompile(`^[1-9][0-9]*$`)
	targetRe    = regexp.MustCompile(`^(movie|tv)/([1-9][0-9]*)(?:-[^/]+)?(?:/season/(0|[1-9][0-9]*))?/?$`)

	defaultOnce  sync.Once
	defaultTable *Table
)

// Target identifies a canonical TMDB movie, TV series, or TV season target.
type Target struct {
	Kind   string // "movie" or "tv"
	ID     string // positive integer string
	Season *int   // optional season number (only valid for Kind == "tv")
}

// String returns the canonical representation (e.g. "movie/123", "tv/456", "tv/456/season/2").
func (t Target) String() string {
	if t.Kind == "" || t.ID == "" {
		return ""
	}
	if t.Season != nil && t.Kind == "tv" {
		return fmt.Sprintf("%s/%s/season/%d", t.Kind, t.ID, *t.Season)
	}
	return t.Kind + "/" + t.ID
}

// BaseTarget returns the series/movie target without any season qualifier.
func (t Target) BaseTarget() Target {
	return Target{Kind: t.Kind, ID: t.ID}
}

// ParseTarget parses either a canonical TMDB target ("movie/123", "tv/456", "tv/456/season/2")
// or an official TMDB URL ("https://www.themoviedb.org/tv/456-title/season/2").
func ParseTarget(raw string) (Target, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return Target{}, fmt.Errorf("empty TMDB target")
	}
	for _, r := range trimmed {
		if r < 32 || r == 127 || r == '\\' || r == ' ' || r == '\t' || r == '\n' || r == '\r' {
			return Target{}, fmt.Errorf("invalid characters in TMDB target")
		}
	}

	pathPart := trimmed
	if strings.Contains(trimmed, "://") {
		u, err := url.Parse(trimmed)
		if err != nil {
			return Target{}, fmt.Errorf("invalid TMDB URL: %w", err)
		}
		if strings.ToLower(u.Scheme) != "https" {
			return Target{}, fmt.Errorf("TMDB URL must use https")
		}
		host := strings.ToLower(u.Hostname())
		if host != "www.themoviedb.org" && host != "themoviedb.org" {
			return Target{}, fmt.Errorf("unexpected TMDB host %q", u.Hostname())
		}
		if u.User != nil {
			return Target{}, fmt.Errorf("TMDB URL must not contain credentials")
		}
		pathPart = strings.TrimPrefix(u.Path, "/")
	}

	m := targetRe.FindStringSubmatch(pathPart)
	if m == nil {
		return Target{}, fmt.Errorf("expected TMDB movie, TV, or season target")
	}
	kind, id, seasonStr := m[1], m[2], m[3]
	if seasonStr != "" {
		if kind != "tv" {
			return Target{}, fmt.Errorf("only TMDB TV entries support seasons")
		}
		seasonNum, err := strconv.Atoi(seasonStr)
		if err != nil || seasonNum < 0 {
			return Target{}, fmt.Errorf("invalid season number %q", seasonStr)
		}
		return Target{Kind: kind, ID: id, Season: &seasonNum}, nil
	}
	return Target{Kind: kind, ID: id}, nil
}

// Table is a read-only Bangumi subject ID -> TMDB target mapping table.
type Table struct {
	entries map[int64]Target
}

// Default returns the embedded Bangumi -> TMDB mapping table loaded once at startup.
func Default() *Table {
	defaultOnce.Do(func() {
		tbl, err := ParseTSV(strings.NewReader(embeddedTSV))
		if err != nil {
			panic("mapping: invalid embedded tmdb_mapping.tsv: " + err.Error())
		}
		defaultTable = tbl
	})
	return defaultTable
}

// NewTable constructs a Table from an explicit map (useful in tests).
func NewTable(entries map[int64]Target) *Table {
	copied := make(map[int64]Target, len(entries))
	for k, v := range entries {
		copied[k] = v
	}
	return &Table{entries: copied}
}

// ParseTSV parses a tab-separated mapping file (<bangumi_subject_id>\t<kind>/<tmdb_id>).
func ParseTSV(r io.Reader) (*Table, error) {
	entries := make(map[int64]Target, 4096)
	scanner := bufio.NewScanner(r)
	lineNo := 0
	for scanner.Scan() {
		lineNo++
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		parts := strings.Split(line, "\t")
		if len(parts) != 2 {
			return nil, fmt.Errorf("line %d: expected 2 tab-separated fields", lineNo)
		}
		if !numericIDRe.MatchString(parts[0]) {
			return nil, fmt.Errorf("line %d: invalid bangumi subject ID %q", lineNo, parts[0])
		}
		subjectID, err := strconv.ParseInt(parts[0], 10, 64)
		if err != nil || subjectID <= 0 {
			return nil, fmt.Errorf("line %d: invalid bangumi subject ID %q", lineNo, parts[0])
		}
		target, err := ParseTarget(parts[1])
		if err != nil {
			return nil, fmt.Errorf("line %d: %w", lineNo, err)
		}
		entries[subjectID] = target
	}
	if err := scanner.Err(); err != nil {
		return nil, fmt.Errorf("scan mapping tsv: %w", err)
	}
	return &Table{entries: entries}, nil
}

// Lookup looks up the TMDB target for a Bangumi subject ID.
func (t *Table) Lookup(bangumiSubjectID int64) (Target, bool) {
	if t == nil {
		return Target{}, false
	}
	target, ok := t.entries[bangumiSubjectID]
	return target, ok
}

// Len returns the number of entries in the mapping table.
func (t *Table) Len() int {
	if t == nil {
		return 0
	}
	return len(t.entries)
}
