// Package scraper implements bounded, credential-isolated single-page public HTML
// title readers for supported anime resource sites (dmhy, Mikan, Nyaa).
// Unknown sites are rejected before any network request is made.
package scraper

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"golang.org/x/net/html"

	"github.com/ogas1024/anitrace/internal/adapter/proxyhttp"
	"github.com/ogas1024/anitrace/internal/domain"
)

const (
	MaxResponseBytes      = 1024 * 1024 // 1 MiB
	DefaultRequestTimeout = 8 * time.Second
	DefaultTotalBudget    = 10 * time.Second
	DefaultUserAgent      = "AniTrace/0.7 (personal resource title reader)"
)

// Options configures a Scraper Client.
type Options struct {
	Proxy           domain.OutboundProxyConfig
	HTTPClient      *http.Client // Optional override for tests.
	RequestTimeout  time.Duration
	TotalBudget     time.Duration
	AllowPrivateIPs bool // Only for tests.
}

type siteReader struct {
	name         string
	canonicalURL func(raw string) (string, error)
	extractTitle func(htmlBody string) (string, error)
}

var (
	dmhyReader = siteReader{
		name:         "dmhy",
		canonicalURL: canonicalDMHYURL,
		extractTitle: extractDMHYTitle,
	}
	mikanReader = siteReader{
		name:         "mikan",
		canonicalURL: canonicalMikanURL,
		extractTitle: extractMikanTitle,
	}
	nyaaReader = siteReader{
		name:         "nyaa",
		canonicalURL: canonicalNyaaURL,
		extractTitle: extractNyaaTitle,
	}

	// Explicit host dispatch table. Unknown hosts never trigger a network call.
	siteReaders = map[string]siteReader{
		"dmhy.org":       dmhyReader,
		"www.dmhy.org":   dmhyReader,
		"share.dmhy.org": dmhyReader,
		"mikanani.me":    mikanReader,
		"mikanime.tv":    mikanReader,
		"nyaa.si":        nyaaReader,
		"www.nyaa.si":    nyaaReader,
	}
)

// ResolveTarget validates rawURL and returns the matched site name and canonical
// fixed-origin HTTPS URL without performing any network I/O.
//
// Returns domain.ErrSourceUnsupported for unregistered hosts and
// domain.ErrValidation for malformed URLs or disallowed paths on supported sites.
func ResolveTarget(rawURL string) (siteName, canonicalURL string, err error) {
	reader, canonical, err := resolveSiteReader(rawURL)
	if err != nil {
		return "", "", err
	}
	return reader.name, canonical, nil
}

func resolveSiteReader(rawURL string) (siteReader, string, error) {
	if strings.TrimSpace(rawURL) == "" || utf8.RuneCountInString(rawURL) > domain.MaxResourceURLLen {
		return siteReader{}, "", fmt.Errorf("%w: source_url must be 1–%d characters", domain.ErrValidation, domain.MaxResourceURLLen)
	}
	if hasDisallowedURLChars(rawURL) {
		return siteReader{}, "", fmt.Errorf("%w: source_url contains disallowed characters", domain.ErrValidation)
	}
	parsed, err := url.Parse(rawURL)
	if err != nil {
		return siteReader{}, "", fmt.Errorf("%w: malformed source_url", domain.ErrValidation)
	}
	host := strings.ToLower(parsed.Hostname())
	reader, ok := siteReaders[host]
	if !ok {
		return siteReader{}, "", fmt.Errorf("%w: 这个站点暂不支持自动读取；请粘贴资源标题，仍可解析标签并保存来源。", domain.ErrSourceUnsupported)
	}
	canonical, err := reader.canonicalURL(rawURL)
	if err != nil {
		return siteReader{}, "", err
	}
	return reader, canonical, nil
}

// Client fetches and extracts release titles from supported public resource pages.
type Client struct {
	httpClient  *http.Client
	totalBudget time.Duration
}

// NewClient constructs a bounded, credential-isolated scraper client using the
// scraper-specific outbound proxy setting (ignoring Bangumi/TMDB proxy toggles and env vars).
func NewClient(opts Options) (*Client, error) {
	reqTimeout := opts.RequestTimeout
	if reqTimeout <= 0 {
		reqTimeout = DefaultRequestTimeout
	}
	totalBudget := opts.TotalBudget
	if totalBudget <= 0 {
		totalBudget = DefaultTotalBudget
	}

	httpClient := opts.HTTPClient
	if httpClient == nil {
		var err error
		httpClient, err = proxyhttp.BuildClient(opts.Proxy, proxyhttp.ServiceScraper, proxyhttp.Options{
			Timeout:         reqTimeout,
			NoRedirects:     true,
			AllowPrivateIPs: opts.AllowPrivateIPs,
		})
		if err != nil {
			return nil, err
		}
	}

	return &Client{
		httpClient:  httpClient,
		totalBudget: totalBudget,
	}, nil
}

// FetchTitle validates rawURL, dispatches to the registered site reader, performs
// a single bounded GET against the canonical fixed origin, and extracts the release title.
func (c *Client) FetchTitle(ctx context.Context, rawURL string) (string, error) {
	reader, canonical, err := resolveSiteReader(rawURL)
	if err != nil {
		return "", err
	}
	htmlBody, err := c.fetchHTML(ctx, canonical)
	if err != nil {
		return "", err
	}
	return reader.extractTitle(htmlBody)
}

func (c *Client) fetchHTML(ctx context.Context, targetURL string) (string, error) {
	reqCtx, cancel := context.WithTimeout(ctx, c.totalBudget)
	defer cancel()

	req, err := http.NewRequestWithContext(reqCtx, http.MethodGet, targetURL, nil)
	if err != nil {
		return "", fmt.Errorf("%w: 读取帖子失败，请手动粘贴标题后继续。", domain.ErrSourceUnavailable)
	}
	req.Header.Set("User-Agent", DefaultUserAgent)
	req.Header.Set("Accept", "text/html")
	// Explicitly request identity encoding so Go does not auto-request/decompress gzip,
	// keeping the 1 MiB byte cap tightly bounded against decompression bombs.
	req.Header.Set("Accept-Encoding", "identity")

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return "", fmt.Errorf("%w: 读取帖子失败，请手动粘贴标题后继续。", domain.ErrSourceUnavailable)
	}
	defer func() { _ = resp.Body.Close() }()

	if resp.StatusCode != http.StatusOK {
		return "", fmt.Errorf("%w: 帖子暂时无法读取，请手动粘贴标题。", domain.ErrSourceUnavailable)
	}

	mediaType := strings.ToLower(strings.TrimSpace(strings.SplitN(resp.Header.Get("Content-Type"), ";", 2)[0]))
	if mediaType != "text/html" {
		return "", fmt.Errorf("%w: 帖子暂时无法读取，请手动粘贴标题。", domain.ErrSourceUnavailable)
	}

	encoding := strings.TrimSpace(resp.Header.Get("Content-Encoding"))
	if encoding != "" && !strings.EqualFold(encoding, "identity") {
		return "", fmt.Errorf("%w: 帖子响应无法读取，请手动粘贴标题。", domain.ErrSourceUnavailable)
	}

	body, err := io.ReadAll(io.LimitReader(resp.Body, MaxResponseBytes+1))
	if err != nil {
		return "", fmt.Errorf("%w: 读取帖子失败，请手动粘贴标题后继续。", domain.ErrSourceUnavailable)
	}
	if len(body) > MaxResponseBytes {
		return "", fmt.Errorf("%w: 帖子内容过大，请手动粘贴标题。", domain.ErrSourceUnavailable)
	}
	return string(body), nil
}

// validateBaseResourceURL enforces strict shared constraints for registered site readers:
// http/https scheme, allowed host, empty or 443 port, no credentials, no query/fragment,
// no percent-encoded or backslash path tricks, and no whitespace/control characters.
func validateBaseResourceURL(raw string, allowedHosts map[string]struct{}, errMsg string) (*url.URL, error) {
	if hasDisallowedURLChars(raw) {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	if strings.ContainsAny(raw, "?#\\") {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	u, err := url.Parse(raw)
	if err != nil {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	scheme := strings.ToLower(u.Scheme)
	if scheme != "http" && scheme != "https" {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	if _, ok := allowedHosts[strings.ToLower(u.Hostname())]; !ok {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	if port := u.Port(); port != "" && port != "443" {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	if u.User != nil || u.RawQuery != "" || u.Fragment != "" {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	// Reject percent-encoded path components such as %2e%2e.
	if u.RawPath != "" || strings.Contains(raw, "%") {
		return nil, fmt.Errorf("%w: %s", domain.ErrValidation, errMsg)
	}
	return u, nil
}

func hasDisallowedURLChars(raw string) bool {
	for _, r := range raw {
		if unicode.IsSpace(r) || r < 32 || r == 127 {
			return true
		}
	}
	return false
}

func hasClass(n *html.Node, want string) bool {
	for _, attr := range n.Attr {
		if attr.Key == "class" {
			for _, cls := range strings.Fields(attr.Val) {
				if cls == want {
					return true
				}
			}
		}
	}
	return false
}

func collectText(n *html.Node) string {
	var b strings.Builder
	var walk func(*html.Node)
	walk = func(cur *html.Node) {
		if cur.Type == html.TextNode {
			b.WriteString(cur.Data)
			return
		}
		for c := cur.FirstChild; c != nil; c = c.NextSibling {
			walk(c)
		}
	}
	walk(n)
	return b.String()
}
