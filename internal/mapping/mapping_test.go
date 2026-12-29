package mapping

import (
	"strings"
	"testing"
)

func TestDefaultEmbeddedSnapshot(t *testing.T) {
	tbl := Default()
	if tbl.Len() < 1000 {
		t.Fatalf("expected embedded snapshot to contain >1000 entries, got %d", tbl.Len())
	}
	target, ok := tbl.Lookup(12)
	if !ok {
		t.Fatalf("expected subject 12 in embedded snapshot")
	}
	if target.Kind != "tv" || target.ID != "37527" || target.String() != "tv/37527" {
		t.Fatalf("unexpected target for subject 12: %+v", target)
	}
}

func TestParseTarget(t *testing.T) {
	tests := []struct {
		raw     string
		want    string
		wantErr bool
	}{
		{raw: "movie/9323", want: "movie/9323"},
		{raw: "tv/37527", want: "tv/37527"},
		{raw: "tv/37527/season/0", want: "tv/37527/season/0"},
		{raw: "tv/37527/season/2", want: "tv/37527/season/2"},
		{raw: "https://www.themoviedb.org/tv/1429-shingeki-no-kyojin/season/4", want: "tv/1429/season/4"},
		{raw: "https://themoviedb.org/movie/129-spirited-away/", want: "movie/129"},
		{raw: "movie/9323/season/1", wantErr: true},
		{raw: "http://www.themoviedb.org/tv/1429", wantErr: true},
		{raw: "https://evil.example/tv/1429", wantErr: true},
		{raw: "tv/0", wantErr: true},
		{raw: "", wantErr: true},
	}

	for _, tc := range tests {
		got, err := ParseTarget(tc.raw)
		if tc.wantErr {
			if err == nil {
				t.Errorf("ParseTarget(%q): expected error, got %+v", tc.raw, got)
			}
			continue
		}
		if err != nil {
			t.Errorf("ParseTarget(%q): unexpected error: %v", tc.raw, err)
			continue
		}
		if got.String() != tc.want {
			t.Errorf("ParseTarget(%q) = %q, want %q", tc.raw, got.String(), tc.want)
		}
	}
}

func TestParseTSV(t *testing.T) {
	tsv := "# comment\n100\ttv/200\n101\tmovie/300\n"
	tbl, err := ParseTSV(strings.NewReader(tsv))
	if err != nil {
		t.Fatalf("ParseTSV error: %v", err)
	}
	if tbl.Len() != 2 {
		t.Fatalf("Len = %d, want 2", tbl.Len())
	}
	if got, ok := tbl.Lookup(101); !ok || got.String() != "movie/300" {
		t.Fatalf("Lookup(101) = %+v, %v", got, ok)
	}
}
