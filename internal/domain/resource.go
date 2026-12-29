package domain

import (
	"fmt"
	"strings"
	"time"
	"unicode/utf8"
)

const (
	MaxReleaseGroups    = 8
	MaxReleaseGroupLen  = 100
	MaxResourceTitleLen = 1000
	MaxResourceURLLen   = 4096
	MaxResourceNoteLen  = 2000
)

var (
	allowedResolutions = map[string]struct{}{
		"480p": {}, "576p": {}, "720p": {}, "1080i": {},
		"1080p": {}, "1440p": {}, "2160p": {}, "4320p": {},
	}
	allowedSources = map[string]struct{}{
		"WebRip": {}, "WEB-DL": {}, "BDRip": {}, "Blu-ray": {}, "DVD": {}, "HDTV": {},
	}
	allowedVideoCodecs = map[string]struct{}{
		"AVC": {}, "HEVC": {}, "AV1": {}, "VP9": {},
	}
	allowedBitDepths = map[int]struct{}{
		8: {}, 10: {}, 12: {},
	}
	allowedAudioCodecs = map[string]struct{}{
		"AAC": {}, "FLAC": {}, "Opus": {}, "AC3": {}, "EAC3": {},
		"DTS": {}, "TrueHD": {}, "MP3": {}, "PCM": {},
	}
	allowedSubtitleLanguages = map[string]struct{}{
		"zh-Hans": {}, "zh-Hant": {}, "ja": {}, "en": {}, "ko": {},
	}
	allowedSubtitleTypes = map[string]struct{}{
		"softsub": {}, "hardsub": {}, "external": {},
	}
)

// ResourceTags holds the 8 structured attributes parsed from a release title or
// manually confirmed by the user. These are local resource metadata only and are
// never synced to Bangumi personal tags.
type ResourceTags struct {
	ReleaseGroups     []string `json:"release_groups" nullable:"false"`
	Resolution        *string  `json:"resolution" nullable:"true"`
	Source            *string  `json:"source" nullable:"true"`
	VideoCodec        *string  `json:"video_codec" nullable:"true"`
	VideoBitDepth     *int     `json:"video_bit_depth" nullable:"true"`
	AudioCodecs       []string `json:"audio_codecs" nullable:"false"`
	SubtitleLanguages []string `json:"subtitle_languages" nullable:"false"`
	SubtitleTypes     []string `json:"subtitle_types" nullable:"false"`
}

// NewEmptyResourceTags returns a ResourceTags with non-nil empty slices.
func NewEmptyResourceTags() ResourceTags {
	return ResourceTags{
		ReleaseGroups:     []string{},
		AudioCodecs:       []string{},
		SubtitleLanguages: []string{},
		SubtitleTypes:     []string{},
	}
}

// EnsureSlicesNonNil replaces nil slices with empty slices so JSON output is consistent.
func (t *ResourceTags) EnsureSlicesNonNil() {
	if t.ReleaseGroups == nil {
		t.ReleaseGroups = []string{}
	}
	if t.AudioCodecs == nil {
		t.AudioCodecs = []string{}
	}
	if t.SubtitleLanguages == nil {
		t.SubtitleLanguages = []string{}
	}
	if t.SubtitleTypes == nil {
		t.SubtitleTypes = []string{}
	}
}

// Validate checks all 8 tag fields against their allowed enumerations, lengths,
// non-blank constraints, and uniqueness rules.
func (t *ResourceTags) Validate() error {
	t.EnsureSlicesNonNil()

	if len(t.ReleaseGroups) > MaxReleaseGroups {
		return fmt.Errorf("%w: release_groups accepts at most %d items", ErrValidation, MaxReleaseGroups)
	}
	seenGroups := make(map[string]struct{}, len(t.ReleaseGroups))
	for _, g := range t.ReleaseGroups {
		if strings.TrimSpace(g) == "" {
			return fmt.Errorf("%w: release_groups must not contain blank items", ErrValidation)
		}
		if utf8.RuneCountInString(g) > MaxReleaseGroupLen {
			return fmt.Errorf("%w: release_group exceeds %d characters", ErrValidation, MaxReleaseGroupLen)
		}
		if _, dup := seenGroups[g]; dup {
			return fmt.Errorf("%w: release_groups must not contain duplicates", ErrValidation)
		}
		seenGroups[g] = struct{}{}
	}

	if t.Resolution != nil {
		if _, ok := allowedResolutions[*t.Resolution]; !ok {
			return fmt.Errorf("%w: unsupported resolution %q", ErrValidation, *t.Resolution)
		}
	}
	if t.Source != nil {
		if _, ok := allowedSources[*t.Source]; !ok {
			return fmt.Errorf("%w: unsupported source %q", ErrValidation, *t.Source)
		}
	}
	if t.VideoCodec != nil {
		if _, ok := allowedVideoCodecs[*t.VideoCodec]; !ok {
			return fmt.Errorf("%w: unsupported video_codec %q", ErrValidation, *t.VideoCodec)
		}
	}
	if t.VideoBitDepth != nil {
		if _, ok := allowedBitDepths[*t.VideoBitDepth]; !ok {
			return fmt.Errorf("%w: unsupported video_bit_depth %d", ErrValidation, *t.VideoBitDepth)
		}
	}

	if err := validateUniqueEnumSlice("audio_codecs", t.AudioCodecs, allowedAudioCodecs, 9); err != nil {
		return err
	}
	if err := validateUniqueEnumSlice("subtitle_languages", t.SubtitleLanguages, allowedSubtitleLanguages, 5); err != nil {
		return err
	}
	if err := validateUniqueEnumSlice("subtitle_types", t.SubtitleTypes, allowedSubtitleTypes, 3); err != nil {
		return err
	}
	return nil
}

func validateUniqueEnumSlice(field string, values []string, allowed map[string]struct{}, maxLen int) error {
	if len(values) > maxLen {
		return fmt.Errorf("%w: %s accepts at most %d items", ErrValidation, field, maxLen)
	}
	seen := make(map[string]struct{}, len(values))
	for _, v := range values {
		if strings.TrimSpace(v) == "" {
			return fmt.Errorf("%w: %s must not contain blank items", ErrValidation, field)
		}
		if _, ok := allowed[v]; !ok {
			return fmt.Errorf("%w: unsupported value %q in %s", ErrValidation, v, field)
		}
		if _, dup := seen[v]; dup {
			return fmt.Errorf("%w: %s must not contain duplicates", ErrValidation, field)
		}
		seen[v] = struct{}{}
	}
	return nil
}

// ResourceInspection is the non-persistent draft result of inspecting a title or URL.
type ResourceInspection struct {
	SourceTitle string       `json:"source_title"`
	Tags        ResourceTags `json:"tags"`
	Warnings    []string     `json:"warnings" nullable:"false"`
}

// ResourceNote is the persisted current resource note attached to a Work.
type ResourceNote struct {
	SourceURL   *string      `json:"source_url"`
	SourceTitle *string      `json:"source_title"`
	Tags        ResourceTags `json:"tags"`
	Note        string       `json:"note"`
	UpdatedAt   *time.Time   `json:"updated_at"`
}
