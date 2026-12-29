package scraper

import (
	"fmt"
	"regexp"
	"strings"
	"unicode/utf8"

	"golang.org/x/net/html"

	"github.com/ogas1024/anitrace/internal/domain"
)

const mikanTitleSuffix = " - Mikan Project"

var (
	mikanAllowedHosts = map[string]struct{}{
		"mikanani.me": {},
		"mikanime.tv": {},
	}
	reMikanEpisodePath = regexp.MustCompile(`(?i)^/Home/Episode/([a-f0-9]{40})$`)
)

func canonicalMikanURL(raw string) (string, error) {
	const errMsg = "自动读取仅支持蜜柑的公开单集资源页；也可以直接粘贴标题。"
	u, err := validateBaseResourceURL(raw, mikanAllowedHosts, errMsg)
	if err != nil {
		return "", err
	}
	match := reMikanEpisodePath.FindStringSubmatch(u.Path)
	if len(match) != 2 {
		return "", fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	return "https://mikanani.me/Home/Episode/" + strings.ToLower(match[1]), nil
}

// ExtractMikanTitle extracts the release title from a public Mikan episode HTML page.
func ExtractMikanTitle(htmlBody string) (string, error) {
	return extractMikanTitle(htmlBody)
}

func extractMikanTitle(htmlBody string) (string, error) {
	doc, err := html.Parse(strings.NewReader(htmlBody))
	if err != nil {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}

	var docTitle string
	var hasEpisodeHeading bool
	var walk func(n *html.Node)
	walk = func(n *html.Node) {
		if n.Type == html.ElementNode {
			if n.Data == "title" && docTitle == "" {
				docTitle = strings.TrimSpace(collectText(n))
			}
			if n.Data == "p" && hasClass(n, "episode-title") {
				hasEpisodeHeading = true
			}
		}
		for c := n.FirstChild; c != nil; c = c.NextSibling {
			walk(c)
		}
	}
	walk(doc)

	if !hasEpisodeHeading || !strings.HasSuffix(docTitle, mikanTitleSuffix) {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}
	releaseTitle := strings.TrimSpace(strings.TrimSuffix(docTitle, mikanTitleSuffix))
	if releaseTitle == "" || utf8.RuneCountInString(releaseTitle) > domain.MaxResourceTitleLen {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}
	return releaseTitle, nil
}
