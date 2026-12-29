package proxyhttp

import (
	"context"
	"fmt"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"strings"
	"time"

	"golang.org/x/net/proxy"

	"github.com/ogas1024/anitrace/internal/domain"
)

type Service string

const (
	ServiceBangumi Service = "bangumi"
	ServiceScraper Service = "scraper"
	ServiceTMDB    Service = "tmdb"
	ServiceDirect  Service = "direct"
)

// Options controls HTTP client behavior built by BuildClient.
type Options struct {
	Timeout         time.Duration
	AllowPrivateIPs bool // Only for tests or explicitly trusted internal targets.
	NoRedirects     bool
}

// ValidateProxyURL verifies that raw is empty or a valid http/https/socks5/socks5h proxy URL.
func ValidateProxyURL(raw string) error {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return nil
	}
	u, err := url.Parse(trimmed)
	if err != nil {
		return fmt.Errorf("%w: invalid proxy URL", domain.ErrInvalidArgument)
	}
	switch strings.ToLower(u.Scheme) {
	case "http", "https", "socks5", "socks5h":
	default:
		return fmt.Errorf("%w: proxy scheme must be http, https, socks5, or socks5h", domain.ErrInvalidArgument)
	}
	if u.Hostname() == "" {
		return fmt.Errorf("%w: proxy host is required", domain.ErrInvalidArgument)
	}
	return nil
}

// ValidateExternalURL verifies that an outbound HTTP target URL uses http/https,
// has no embedded credentials, and does not target a literal private/loopback IP.
func ValidateExternalURL(raw string, allowPrivateIPs bool) (*url.URL, error) {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil {
		return nil, fmt.Errorf("%w: malformed URL", domain.ErrUnsafeURL)
	}
	scheme := strings.ToLower(u.Scheme)
	if scheme != "http" && scheme != "https" {
		return nil, fmt.Errorf("%w: only http and https schemes are allowed", domain.ErrUnsafeURL)
	}
	if u.User != nil {
		return nil, fmt.Errorf("%w: URL must not contain credentials", domain.ErrUnsafeURL)
	}
	host := u.Hostname()
	if host == "" {
		return nil, fmt.Errorf("%w: missing host", domain.ErrUnsafeURL)
	}
	if !allowPrivateIPs {
		lowerHost := strings.ToLower(host)
		if lowerHost == "localhost" || strings.HasSuffix(lowerHost, ".localhost") {
			return nil, fmt.Errorf("%w: localhost is not allowed", domain.ErrUnsafeURL)
		}
		if addr, err := netip.ParseAddr(host); err == nil {
			if isBlockedAddr(addr) {
				return nil, fmt.Errorf("%w: private or reserved IP address", domain.ErrUnsafeURL)
			}
		}
	}
	return u, nil
}

// ShouldUseProxy reports whether the given service is configured to route via the outbound proxy.
func ShouldUseProxy(cfg domain.OutboundProxyConfig, svc Service) bool {
	if strings.TrimSpace(cfg.URL) == "" {
		return false
	}
	switch svc {
	case ServiceBangumi:
		return cfg.UseForBangumi
	case ServiceScraper:
		return cfg.UseForScraper
	case ServiceTMDB:
		return cfg.UseForTMDB
	case ServiceDirect:
		return false
	default:
		return false
	}
}

// BuildClient constructs an *http.Client honoring per-service outbound proxy selection
// (HTTP/HTTPS/SOCKS5) and SSRF protection against private/loopback IP addresses.
func BuildClient(cfg domain.OutboundProxyConfig, svc Service, opts Options) (*http.Client, error) {
	timeout := opts.Timeout
	if timeout <= 0 {
		timeout = 15 * time.Second
	}

	baseDialer := &net.Dialer{
		Timeout:   10 * time.Second,
		KeepAlive: 30 * time.Second,
	}

	transport := &http.Transport{
		ForceAttemptHTTP2:     true,
		MaxIdleConns:          32,
		IdleConnTimeout:       60 * time.Second,
		TLSHandshakeTimeout:   10 * time.Second,
		ExpectContinueTimeout: 1 * time.Second,
	}

	useProxy := ShouldUseProxy(cfg, svc)
	if useProxy {
		if err := ValidateProxyURL(cfg.URL); err != nil {
			return nil, err
		}
		proxyURL, err := url.Parse(strings.TrimSpace(cfg.URL))
		if err != nil {
			return nil, fmt.Errorf("%w: invalid proxy URL", domain.ErrInvalidArgument)
		}

		switch strings.ToLower(proxyURL.Scheme) {
		case "http", "https":
			transport.Proxy = http.ProxyURL(proxyURL)
			transport.DialContext = baseDialer.DialContext
		case "socks5", "socks5h":
			socksDialer, err := proxy.FromURL(proxyURL, baseDialer)
			if err != nil {
				return nil, fmt.Errorf("configure socks5 proxy: %w", err)
			}
			if ctxDialer, ok := socksDialer.(proxy.ContextDialer); ok {
				transport.DialContext = ctxDialer.DialContext
			} else {
				transport.DialContext = func(_ context.Context, network, addr string) (net.Conn, error) {
					return socksDialer.Dial(network, addr)
				}
			}
		}
	} else {
		transport.DialContext = safeDialContext(baseDialer, opts.AllowPrivateIPs)
	}

	var wrappedTransport http.RoundTripper = transport
	if !opts.AllowPrivateIPs {
		wrappedTransport = &ssrfGuardRoundTripper{base: transport}
	}

	client := &http.Client{
		Transport: wrappedTransport,
		Timeout:   timeout,
	}
	if opts.NoRedirects {
		client.CheckRedirect = func(_ *http.Request, _ []*http.Request) error {
			return http.ErrUseLastResponse
		}
	} else if !opts.AllowPrivateIPs {
		client.CheckRedirect = func(req *http.Request, via []*http.Request) error {
			if len(via) >= 5 {
				return fmt.Errorf("%w: stopped after 5 redirects", domain.ErrUnsafeURL)
			}
			if _, err := ValidateExternalURL(req.URL.String(), false); err != nil {
				return err
			}
			return nil
		}
	}
	return client, nil
}

type ssrfGuardRoundTripper struct {
	base http.RoundTripper
}

func (rt *ssrfGuardRoundTripper) RoundTrip(req *http.Request) (*http.Response, error) {
	if _, err := ValidateExternalURL(req.URL.String(), false); err != nil {
		return nil, err
	}
	return rt.base.RoundTrip(req)
}

func safeDialContext(dialer *net.Dialer, allowPrivateIPs bool) func(ctx context.Context, network, addr string) (net.Conn, error) {
	return func(ctx context.Context, network, addr string) (net.Conn, error) {
		if allowPrivateIPs {
			return dialer.DialContext(ctx, network, addr)
		}
		host, port, err := net.SplitHostPort(addr)
		if err != nil {
			return nil, fmt.Errorf("%w: %w", domain.ErrUnsafeURL, err)
		}
		ips, err := net.DefaultResolver.LookupNetIP(ctx, "ip", host)
		if err != nil {
			return nil, err
		}
		if len(ips) == 0 {
			return nil, fmt.Errorf("%w: no IP addresses resolved for %s", domain.ErrUnsafeURL, host)
		}
		for _, ip := range ips {
			if isBlockedAddr(ip) {
				return nil, fmt.Errorf("%w: resolved to disallowed IP %s", domain.ErrUnsafeURL, ip)
			}
		}
		return dialer.DialContext(ctx, network, net.JoinHostPort(ips[0].String(), port))
	}
}

var cgnatPrefix = netip.MustParsePrefix("100.64.0.0/10")

func isBlockedAddr(addr netip.Addr) bool {
	addr = addr.Unmap()
	return !addr.IsValid() ||
		addr.IsLoopback() ||
		addr.IsPrivate() ||
		addr.IsLinkLocalUnicast() ||
		addr.IsLinkLocalMulticast() ||
		addr.IsMulticast() ||
		addr.IsUnspecified() ||
		cgnatPrefix.Contains(addr)
}
