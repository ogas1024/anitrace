package scraper

import (
	"fmt"
	"regexp"
	"strings"
	"unicode/utf8"

	"golang.org/x/net/html"

	"github.com/ogas1024/anitrace/internal/domain"
)

const nyaaTitleSuffix = " :: Nyaa"

var (
	nyaaAllowedHosts = map[string]struct{}{
		"nyaa.si":     {},
		"www.nyaa.si": {},
	}
	reNyaaViewPath = regexp.MustCompile(`^/view/([1-9][0-9]*)$`)
)

func canonicalNyaaURL(raw string) (string, error) {
	const errMsg = "自动读取仅支持 Nyaa 的公开资源详情页（/view/<ID>）；也可以直接粘贴标题。"
	u, err := validateBaseResourceURL(raw, nyaaAllowedHosts, errMsg)
	if err != nil {
		return "", err
	}
	match := reNyaaViewPath.FindStringSubmatch(u.Path)
	if len(match) != 2 {
		return "", fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	return "https://nyaa.si/view/" + match[1], nil
}

// ExtractNyaaTitle extracts the release title from a public Nyaa torrent view HTML page.
// Requires both a valid Nyaa document title ending with " :: Nyaa" and the torrent
// panel heading (`div.panel-heading > h3.panel-title`) so challenge/404 pages are rejected.
func ExtractNyaaTitle(htmlBody string) (string, error) {
	return extractNyaaTitle(htmlBody)
}

func extractNyaaTitle(htmlBody string) (string, error) {
	doc, err := html.Parse(strings.NewReader(htmlBody))
	if err != nil {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}

	var docTitle string
	var panelTitle string
	var foundPanelTitle bool

	var walk func(n *html.Node, inPanelHeading bool)
	walk = func(n *html.Node, inPanelHeading bool) {
		nextInHeading := inPanelHeading
		if n.Type == html.ElementNode {
			if n.Data == "title" && docTitle == "" {
				docTitle = strings.TrimSpace(collectText(n))
			}
			if n.Data == "div" && hasClass(n, "panel-heading") {
				nextInHeading = true
			}
			if inPanelHeading && !foundPanelTitle && n.Data == "h3" && hasClass(n, "panel-title") {
				panelTitle = strings.TrimSpace(collectText(n))
				foundPanelTitle = true
			}
		}
		for c := n.FirstChild; c != nil; c = c.NextSibling {
			walk(c, nextInHeading)
		}
	}
	walk(doc, false)

	if !foundPanelTitle || !strings.HasSuffix(docTitle, nyaaTitleSuffix) {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}
	titlePrefix := strings.TrimSpace(strings.TrimSuffix(docTitle, nyaaTitleSuffix))
	if titlePrefix == "" || panelTitle == "" || utf8.RuneCountInString(panelTitle) > domain.MaxResourceTitleLen {
		return "", fmt.Errorf("%w: 未找到帖子标题，请手动粘贴；已有资源不会改变。", domain.ErrSourceUnavailable)
	}
	return panelTitle, nil
}
