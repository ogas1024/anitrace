package scraper

import (
	"fmt"
	"regexp"
	"strings"
	"unicode/utf8"

	"golang.org/x/net/html"

	"github.com/ogas1024/anitrace/internal/domain"
)

var (
	dmhyAllowedHosts = map[string]struct{}{
		"dmhy.org":       {},
		"www.dmhy.org":   {},
		"share.dmhy.org": {},
	}
	reDMHYTopicPath = regexp.MustCompile(`^/topics/view/[1-9][0-9]*(?:_[A-Za-z0-9_.-]+)?\.html$`)
)

func canonicalDMHYURL(raw string) (string, error) {
	const errMsg = "自动读取仅支持 dmhy 的公开帖子链接；也可以直接粘贴标题。"
	u, err := validateBaseResourceURL(raw, dmhyAllowedHosts, errMsg)
	if err != nil {
		return "", err
	}
	if !reDMHYTopicPath.MatchString(u.Path) {
		return "", fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	return "https://dmhy.org" + u.Path, nil
}

// ExtractDMHYTitle extracts the release title from a dmhy topic HTML page (.topic-title h3).
func ExtractDMHYTitle(htmlBody string) (string, error) {
	return extractDMHYTitle(htmlBody)
}

func extractDMHYTitle(htmlBody string) (string, error) {
	doc, err := html.Parse(strings.NewReader(htmlBody))
	if err != nil {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}

	var found string
	var matched bool
	var walk func(n *html.Node, inTopic bool)
	walk = func(n *html.Node, inTopic bool) {
		if matched {
			return
		}
		nextInTopic := inTopic
		if n.Type == html.ElementNode {
			if n.Data == "div" && hasClass(n, "topic-title") {
				nextInTopic = true
			}
			if inTopic && n.Data == "h3" {
				found = strings.TrimSpace(collectText(n))
				matched = true
				return
			}
		}
		for c := n.FirstChild; c != nil; c = c.NextSibling {
			walk(c, nextInTopic)
		}
	}
	walk(doc, false)

	if !matched || found == "" || utf8.RuneCountInString(found) > domain.MaxResourceTitleLen {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}
	return found, nil
}
