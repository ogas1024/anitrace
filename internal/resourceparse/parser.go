// Package resourceparse provides deterministic, pure-text parsing of anime release
// titles into 8 structured resource tag suggestions and human-readable warnings.
// It performs zero network I/O and never persists data.
package resourceparse

import (
	"fmt"
	"regexp"
	"strings"
	"unicode/utf8"

	"golang.org/x/text/unicode/norm"

	"github.com/ogas1024/anitrace/internal/domain"
)

type stringRule struct {
	value string
	re    *regexp.Regexp
}

type intRule struct {
	value int
	re    *regexp.Regexp
}

var (
	resolutionRules = []stringRule{
		{value: "480p", re: regexp.MustCompile(`(?i)480p`)},
		{value: "576p", re: regexp.MustCompile(`(?i)576p`)},
		{value: "720p", re: regexp.MustCompile(`(?i)720p`)},
		{value: "1080i", re: regexp.MustCompile(`(?i)1080i`)},
		{value: "1080p", re: regexp.MustCompile(`(?i)1080p`)},
		{value: "1440p", re: regexp.MustCompile(`(?i)1440p`)},
		{value: "2160p", re: regexp.MustCompile(`(?i)2160p|4k`)},
		{value: "4320p", re: regexp.MustCompile(`(?i)4320p|8k`)},
	}

	sourceRules = []stringRule{
		{value: "WebRip", re: regexp.MustCompile(`(?i)web[- _]?rip`)},
		{value: "WEB-DL", re: regexp.MustCompile(`(?i)web[- _]?dl`)},
		{value: "BDRip", re: regexp.MustCompile(`(?i)bd[- _]?rip`)},
		{value: "Blu-ray", re: regexp.MustCompile(`(?i)blu[- ]?ray|bd`)},
		{value: "DVD", re: regexp.MustCompile(`(?i)dvd(?:rip)?`)},
		{value: "HDTV", re: regexp.MustCompile(`(?i)hdtv`)},
	}

	videoCodecRules = []stringRule{
		{value: "AVC", re: regexp.MustCompile(`(?i)avc|h\.?264|x264`)},
		{value: "HEVC", re: regexp.MustCompile(`(?i)hevc|h\.?265|x265`)},
		{value: "AV1", re: regexp.MustCompile(`(?i)av1`)},
		{value: "VP9", re: regexp.MustCompile(`(?i)vp9`)},
	}

	videoBitDepthRules = []intRule{
		{value: 8, re: regexp.MustCompile(`(?i)8[- _]?bits?`)},
		{value: 10, re: regexp.MustCompile(`(?i)10[- _]?bits?|hi10p`)},
		{value: 12, re: regexp.MustCompile(`(?i)12[- _]?bits?`)},
	}

	audioCodecRules = []stringRule{
		{value: "AAC", re: regexp.MustCompile(`(?i)aac(?:[- ]?lc)?`)},
		{value: "FLAC", re: regexp.MustCompile(`(?i)flac`)},
		{value: "Opus", re: regexp.MustCompile(`(?i)opus`)},
		{value: "AC3", re: regexp.MustCompile(`(?i)ac-?3`)},
		{value: "EAC3", re: regexp.MustCompile(`(?i)e-?ac-?3|ddp`)},
		{value: "DTS", re: regexp.MustCompile(`(?i)dts(?:-hd(?:[- ]ma)?)?`)},
		{value: "TrueHD", re: regexp.MustCompile(`(?i)truehd`)},
		{value: "MP3", re: regexp.MustCompile(`(?i)mp3`)},
		{value: "PCM", re: regexp.MustCompile(`(?i)l?pcm`)},
	}

	reNormalizeEAC3 = regexp.MustCompile(`(?i)e-?ac-?3`)

	// Explicit subtitle language markers only; bare "双语" does not imply languages.
	reSimplifiedZH    = regexp.MustCompile(`简繁|簡繁|繁简|繁簡|简体|簡體|简中|簡中|简日|簡日|简英|簡英`)
	reSimplifiedASCII = regexp.MustCompile(`(?i)chs|sc|gb`)

	reTraditionalZH    = regexp.MustCompile(`简繁|簡繁|繁简|繁簡|繁体|繁體|繁中|繁日|繁英`)
	reTraditionalASCII = regexp.MustCompile(`(?i)cht|tc|big5`)

	reJaZH    = regexp.MustCompile(`[简簡繁中]日(?:双语|雙語|字幕)|日[中简簡繁](?:双语|雙語|字幕)|日[文语語]字幕`)
	reJaASCII = regexp.MustCompile(`(?i)(?:jpn|japanese)[- _]+subs?`)

	reEnZH    = regexp.MustCompile(`[简簡繁中]英(?:双语|雙語|字幕)|英[文语語]字幕`)
	reEnASCII = regexp.MustCompile(`(?i)(?:eng|english)[- _]+subs?`)

	reKoZH    = regexp.MustCompile(`韩[文语]字幕|韓[文語]字幕`)
	reKoASCII = regexp.MustCompile(`(?i)(?:kor|korean)[- _]+subs?`)

	reBilingual = regexp.MustCompile(`双语|雙語`)

	subtitleTypeRules = []stringRule{
		{value: "softsub", re: regexp.MustCompile(`(?i)内封|內封|softsub`)},
		{value: "hardsub", re: regexp.MustCompile(`(?i)内嵌|內嵌|硬字幕|hardsub`)},
		{value: "external", re: regexp.MustCompile(`(?i)外挂|外掛|外置字幕|external\s+sub`)},
	}

	// Leading bracketed release groups only.
	knownReleaseGroups = map[string]string{
		"lolihouse":  "LoliHouse",
		"vcb-studio": "VCB-Studio",
		"erai-raws":  "Erai-raws",
		"subsplease": "SubsPlease",
	}

	reLeadingBrackets = regexp.MustCompile(`^\s*((?:\[[^\[\]]+\]\s*)+)`)
	reBracketBlock    = regexp.MustCompile(`\[([^\[\]]+)\]`)
	reGroupSplitter   = regexp.MustCompile(`\s*(?:&|×|\+)\s*`)
	reGroupSuffix     = regexp.MustCompile(`(?:字幕[组組]|[汉漢]化[组組]|[压壓]制[组組])$`)
	bracketReplacer   = strings.NewReplacer("【", "[", "】", "]")
)

// ParseTitle parses any release title string into structured 8-tag draft suggestions
// and human-readable warnings, preserving the original title verbatim.
func ParseTitle(title string) (domain.ResourceInspection, error) {
	if strings.TrimSpace(title) == "" || utf8.RuneCountInString(title) > domain.MaxResourceTitleLen {
		return domain.ResourceInspection{}, fmt.Errorf("%w: title must be 1–%d non-blank characters", domain.ErrValidation, domain.MaxResourceTitleLen)
	}

	text := bracketReplacer.Replace(norm.NFKC.String(title))
	tags := domain.NewEmptyResourceTags()
	warnings := make([]string, 0)

	// 1. Single-value technical attributes (leave empty + warn on conflict).
	if val, conflict := matchSingleString(resolutionRules, text); conflict {
		warnings = append(warnings, "标题出现多个分辨率，已留空，请确认。")
	} else if val != nil {
		tags.Resolution = val
	}

	if val, conflict := matchSingleString(sourceRules, text); conflict {
		warnings = append(warnings, "标题出现多个片源，已留空，请确认。")
	} else if val != nil {
		tags.Source = val
	}

	if val, conflict := matchSingleString(videoCodecRules, text); conflict {
		warnings = append(warnings, "标题出现多个视频编码，已留空，请确认。")
	} else if val != nil {
		tags.VideoCodec = val
	}

	if val, conflict := matchSingleInt(videoBitDepthRules, text); conflict {
		warnings = append(warnings, "标题出现多个位深，已留空，请确认。")
	} else if val != nil {
		tags.VideoBitDepth = val
	}

	// 2. Audio codecs (multi-value). Normalize E-AC3 first so it never also triggers AC3.
	audioTarget := reNormalizeEAC3.ReplaceAllString(text, "EAC3")
	for _, rule := range audioCodecRules {
		if matchesASCIIBoundary(rule.re, audioTarget) {
			tags.AudioCodecs = append(tags.AudioCodecs, rule.value)
		}
	}

	// 3. Subtitle languages (multi-value, explicit markers only).
	if reSimplifiedZH.MatchString(text) || matchesASCIIBoundary(reSimplifiedASCII, text) {
		tags.SubtitleLanguages = append(tags.SubtitleLanguages, "zh-Hans")
	}
	if reTraditionalZH.MatchString(text) || matchesASCIIBoundary(reTraditionalASCII, text) {
		tags.SubtitleLanguages = append(tags.SubtitleLanguages, "zh-Hant")
	}
	if reJaZH.MatchString(text) || matchesASCIIBoundary(reJaASCII, text) {
		tags.SubtitleLanguages = append(tags.SubtitleLanguages, "ja")
	}
	if reEnZH.MatchString(text) || matchesASCIIBoundary(reEnASCII, text) {
		tags.SubtitleLanguages = append(tags.SubtitleLanguages, "en")
	}
	if reKoZH.MatchString(text) || matchesASCIIBoundary(reKoASCII, text) {
		tags.SubtitleLanguages = append(tags.SubtitleLanguages, "ko")
	}
	if reBilingual.MatchString(text) && len(tags.SubtitleLanguages) < 2 {
		warnings = append(warnings, "“双语”未指明完整字幕语言，请确认；不会根据作品语言猜测。")
	}

	// 4. Subtitle packaging types (multi-value).
	hasHardsub := false
	for _, rule := range subtitleTypeRules {
		if rule.re.MatchString(text) {
			tags.SubtitleTypes = append(tags.SubtitleTypes, rule.value)
			if rule.value == "hardsub" {
				hasHardsub = true
			}
		}
	}
	if hasHardsub {
		warnings = append(warnings, "标题“内嵌/硬字幕”按压入画面识别，命名可能不严谨，可手动修正。")
	}

	// 5. Release groups (leading brackets only, known groups or explicit group suffixes).
	if prefixMatch := reLeadingBrackets.FindStringSubmatch(text); len(prefixMatch) == 2 {
		seen := make(map[string]struct{})
		for _, blockMatch := range reBracketBlock.FindAllStringSubmatch(prefixMatch[1], -1) {
			for _, rawCandidate := range reGroupSplitter.Split(blockMatch[1], -1) {
				candidate := strings.TrimSpace(rawCandidate)
				if candidate == "" {
					continue
				}
				var group string
				if canonical, ok := knownReleaseGroups[strings.ToLower(candidate)]; ok {
					group = canonical
				} else if reGroupSuffix.MatchString(candidate) {
					group = candidate
				} else {
					continue
				}
				if _, dup := seen[group]; dup {
					continue
				}
				if utf8.RuneCountInString(group) <= domain.MaxReleaseGroupLen && len(tags.ReleaseGroups) < domain.MaxReleaseGroups {
					seen[group] = struct{}{}
					tags.ReleaseGroups = append(tags.ReleaseGroups, group)
				}
			}
		}
	}
	if len(tags.ReleaseGroups) == 0 {
		warnings = append(warnings, "未可靠识别发布组，可手动填写；不会把第一个方括号直接当组名。")
	}

	return domain.ResourceInspection{
		SourceTitle: title,
		Tags:        tags,
		Warnings:    warnings,
	}, nil
}

func matchSingleString(rules []stringRule, text string) (val *string, conflict bool) {
	var matched []string
	for _, rule := range rules {
		if matchesASCIIBoundary(rule.re, text) {
			matched = append(matched, rule.value)
		}
	}
	if len(matched) == 1 {
		v := matched[0]
		return &v, false
	}
	if len(matched) > 1 {
		return nil, true
	}
	return nil, false
}

func matchSingleInt(rules []intRule, text string) (val *int, conflict bool) {
	var matched []int
	for _, rule := range rules {
		if matchesASCIIBoundary(rule.re, text) {
			matched = append(matched, rule.value)
		}
	}
	if len(matched) == 1 {
		v := matched[0]
		return &v, false
	}
	if len(matched) > 1 {
		return nil, true
	}
	return nil, false
}

// matchesASCIIBoundary emulates Python's `(?<![a-z0-9])(?:pattern)(?![a-z0-9])`
// using RE2-compatible scanning so patterns are bounded away from adjacent ASCII letters/digits.
func matchesASCIIBoundary(re *regexp.Regexp, text string) bool {
	offset := 0
	for offset < len(text) {
		loc := re.FindStringIndex(text[offset:])
		if loc == nil {
			return false
		}
		start := offset + loc[0]
		end := offset + loc[1]
		prevOK := start == 0 || !isASCIIAlphaNum(text[start-1])
		nextOK := end == len(text) || !isASCIIAlphaNum(text[end])
		if prevOK && nextOK {
			return true
		}
		_, size := utf8.DecodeRuneInString(text[start:])
		if size < 1 {
			size = 1
		}
		offset = start + size
	}
	return false
}

func isASCIIAlphaNum(b byte) bool {
	return (b >= 'a' && b <= 'z') || (b >= 'A' && b <= 'Z') || (b >= '0' && b <= '9')
}
