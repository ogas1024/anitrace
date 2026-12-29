package resourceparse_test

import (
	"errors"
	"reflect"
	"strings"
	"testing"

	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/resourceparse"
)

func strPtr(s string) *string { return &s }
func intPtr(i int) *int       { return &i }

func TestParseTitleUserExample(t *testing.T) {
	t.Parallel()
	const title = "[LoliHouse] 碧蓝之海 第三季 / Grand Blue S3 - 12 [WebRip 1080p HEVC-10bit AAC][简繁内封字幕]"

	res, err := resourceparse.ParseTitle(title)
	if err != nil {
		t.Fatalf("ParseTitle() error = %v", err)
	}
	if res.SourceTitle != title {
		t.Fatalf("SourceTitle = %q, want %q", res.SourceTitle, title)
	}
	want := domain.ResourceTags{
		ReleaseGroups:     []string{"LoliHouse"},
		Resolution:        strPtr("1080p"),
		Source:            strPtr("WebRip"),
		VideoCodec:        strPtr("HEVC"),
		VideoBitDepth:     intPtr(10),
		AudioCodecs:       []string{"AAC"},
		SubtitleLanguages: []string{"zh-Hans", "zh-Hant"},
		SubtitleTypes:     []string{"softsub"},
	}
	if !reflect.DeepEqual(res.Tags, want) {
		t.Fatalf("Tags = %+v, want %+v", res.Tags, want)
	}
	if len(res.Warnings) != 0 {
		t.Fatalf("Warnings = %v, want empty", res.Warnings)
	}
}

func TestParseTitleVariantsAndCounterExamples(t *testing.T) {
	t.Parallel()

	tests := []struct {
		name         string
		title        string
		wantTags     domain.ResourceTags
		wantWarnings int
	}{
		{
			name:  "fullwidth NFKC and traditional brackets",
			title: "【VCB-Studio】示例 [ＢＤＲｉｐ １０８０Ｐ x265 FLAC][繁體外掛字幕]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{"VCB-Studio"},
				Resolution:        strPtr("1080p"),
				Source:            strPtr("BDRip"),
				VideoCodec:        strPtr("HEVC"),
				VideoBitDepth:     nil,
				AudioCodecs:       []string{"FLAC"},
				SubtitleLanguages: []string{"zh-Hant"},
				SubtitleTypes:     []string{"external"},
			},
			wantWarnings: 0,
		},
		{
			name:  "joint release groups with suffix and E-AC3 isolation",
			title: "[新番][示例字幕组&LoliHouse] 作品 [WEB-DL 4K AV1 E-AC3] [CHS&CHT]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{"示例字幕组", "LoliHouse"},
				Resolution:        strPtr("2160p"),
				Source:            strPtr("WEB-DL"),
				VideoCodec:        strPtr("AV1"),
				VideoBitDepth:     nil,
				AudioCodecs:       []string{"EAC3"},
				SubtitleLanguages: []string{"zh-Hans", "zh-Hant"},
				SubtitleTypes:     []string{},
			},
			wantWarnings: 0,
		},
		{
			name:  "joint release with cross and plus separators",
			title: "[星光壓制組 × 某漢化組 + SubsPlease] Show [HDTV 720p Hi10P AAC-LC DTS-HD MA][ENG sub][Softsub]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{"星光壓制組", "某漢化組", "SubsPlease"},
				Resolution:        strPtr("720p"),
				Source:            strPtr("HDTV"),
				VideoCodec:        nil,
				VideoBitDepth:     intPtr(10),
				AudioCodecs:       []string{"AAC", "DTS"},
				SubtitleLanguages: []string{"en"},
				SubtitleTypes:     []string{"softsub"},
			},
			wantWarnings: 0,
		},
		{
			name:  "conflicts leave single-value fields nil and warn",
			title: "[1080p] 动画 [HEVC / AVC][720p][8bit 10bit]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{},
				Resolution:        nil,
				Source:            nil,
				VideoCodec:        nil,
				VideoBitDepth:     nil,
				AudioCodecs:       []string{},
				SubtitleLanguages: []string{},
				SubtitleTypes:     []string{},
			},
			wantWarnings: 4, // resolution, codec, bit depth, unknown release group
		},
		{
			name:  "counter-example: bare bilingual and audio language never imply subtitle languages",
			title: "[整理搬运] 标题 2026 S3 - 12 END [双语] [JPN audio]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{},
				Resolution:        nil,
				Source:            nil,
				VideoCodec:        nil,
				VideoBitDepth:     nil,
				AudioCodecs:       []string{},
				SubtitleLanguages: []string{},
				SubtitleTypes:     []string{},
			},
			wantWarnings: 2, // bilingual warning + unknown release group
		},
		{
			name:  "hardsub warning and zh-Hans + ja",
			title: "作品 [简日双语内嵌][H.264 AAC]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{},
				Resolution:        nil,
				Source:            nil,
				VideoCodec:        strPtr("AVC"),
				VideoBitDepth:     nil,
				AudioCodecs:       []string{"AAC"},
				SubtitleLanguages: []string{"zh-Hans", "ja"},
				SubtitleTypes:     []string{"hardsub"},
			},
			wantWarnings: 2, // hardsub warning + unknown release group
		},
		{
			name:  "counter-example: unknown leading group and English title with Japanese word",
			title: "[陌生名称] Japanese Story [1080p WebRip HEVC]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{},
				Resolution:        strPtr("1080p"),
				Source:            strPtr("WebRip"),
				VideoCodec:        strPtr("HEVC"),
				VideoBitDepth:     nil,
				AudioCodecs:       []string{},
				SubtitleLanguages: []string{},
				SubtitleTypes:     []string{},
			},
			wantWarnings: 1, // unknown release group
		},
		{
			name:  "Nyaa SubsPlease 1080p release",
			title: "[SubsPlease] Sousou no Frieren - 28 (1080p) [ABC01234].mkv",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{"SubsPlease"},
				Resolution:        strPtr("1080p"),
				Source:            nil,
				VideoCodec:        nil,
				VideoBitDepth:     nil,
				AudioCodecs:       []string{},
				SubtitleLanguages: []string{},
				SubtitleTypes:     []string{},
			},
			wantWarnings: 0,
		},
		{
			name:  "Blu-ray 8K VP9 12bit TrueHD LPCM Korean subs",
			title: "[Erai-raws] Movie [Blu-ray 8K VP9 12-bit TrueHD LPCM][韩文字幕][External Sub]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{"Erai-raws"},
				Resolution:        strPtr("4320p"),
				Source:            strPtr("Blu-ray"),
				VideoCodec:        strPtr("VP9"),
				VideoBitDepth:     intPtr(12),
				AudioCodecs:       []string{"TrueHD", "PCM"},
				SubtitleLanguages: []string{"ko"},
				SubtitleTypes:     []string{"external"},
			},
			wantWarnings: 0,
		},
		{
			name:  "boundary check prevents false positives inside words",
			title: "[LoliHouse] x26410bit a1080p bdripper ac3000 mp3player [DVDRip 480p Opus AC3 MP3]",
			wantTags: domain.ResourceTags{
				ReleaseGroups:     []string{"LoliHouse"},
				Resolution:        strPtr("480p"),
				Source:            strPtr("DVD"),
				VideoCodec:        nil,
				VideoBitDepth:     nil,
				AudioCodecs:       []string{"Opus", "AC3", "MP3"},
				SubtitleLanguages: []string{},
				SubtitleTypes:     []string{},
			},
			wantWarnings: 0,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			got, err := resourceparse.ParseTitle(tc.title)
			if err != nil {
				t.Fatalf("ParseTitle() error = %v", err)
			}
			if got.SourceTitle != tc.title {
				t.Fatalf("SourceTitle mutated: got %q, want %q", got.SourceTitle, tc.title)
			}
			if !reflect.DeepEqual(got.Tags, tc.wantTags) {
				t.Fatalf("Tags mismatch:\n got:  %+v\n want: %+v", got.Tags, tc.wantTags)
			}
			if len(got.Warnings) != tc.wantWarnings {
				t.Fatalf("Warnings count = %d (%v), want %d", len(got.Warnings), got.Warnings, tc.wantWarnings)
			}
		})
	}
}

func TestParseTitleConflictsAndValidation(t *testing.T) {
	t.Parallel()

	res, err := resourceparse.ParseTitle("[LoliHouse] [1080p 720p] [BDRip WebRip] [双语]")
	if err != nil {
		t.Fatalf("ParseTitle() error = %v", err)
	}
	if len(res.Warnings) != 3 {
		t.Fatalf("Warnings = %v (len %d), want 3", res.Warnings, len(res.Warnings))
	}
	if res.Tags.Resolution != nil || res.Tags.Source != nil {
		t.Fatalf("conflicting fields must stay nil: resolution=%v source=%v", res.Tags.Resolution, res.Tags.Source)
	}

	for _, invalid := range []string{"", "   \t\n  ", strings.Repeat("x", 1001)} {
		_, err := resourceparse.ParseTitle(invalid)
		if !errors.Is(err, domain.ErrValidation) {
			t.Fatalf("ParseTitle(%q) err = %v, want ErrValidation", invalid, err)
		}
	}
}
