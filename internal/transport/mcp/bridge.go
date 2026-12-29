package mcp

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"strings"
	"time"

	sdkmcp "github.com/modelcontextprotocol/go-sdk/mcp"
)

// BridgeConfig configures the local Stdio -> remote Streamable HTTP /mcp bridge.
type BridgeConfig struct {
	BaseURL    string
	Token      string
	Version    string
	HTTPClient *http.Client
}

type bearerRoundTripper struct {
	base  http.RoundTripper
	token string
}

func (b *bearerRoundTripper) RoundTrip(req *http.Request) (*http.Response, error) {
	clone := req.Clone(req.Context())
	clone.Header.Set("Authorization", "Bearer "+b.token)
	base := b.base
	if base == nil {
		base = http.DefaultTransport
	}
	return base.RoundTrip(clone)
}

// RunStdioBridge bridges a local MCP client speaking Stdio to a remote AniTrace /mcp
// Streamable HTTP endpoint authenticated with a Bearer API token.
func RunStdioBridge(ctx context.Context, cfg BridgeConfig) error {
	return RunBridge(ctx, cfg, &sdkmcp.StdioTransport{})
}

// RunBridge connects to the remote AniTrace /mcp endpoint, mirrors all remote tools
// verbatim onto a local MCP server, and serves them over serverTransport.
func RunBridge(ctx context.Context, cfg BridgeConfig, serverTransport sdkmcp.Transport) error {
	endpoint, err := buildMCPEndpoint(cfg.BaseURL)
	if err != nil {
		return err
	}
	token := strings.TrimSpace(cfg.Token)
	if token == "" {
		return errors.New("API token is required (set ANITRACE_TOKEN or --token)")
	}

	ver := strings.TrimSpace(cfg.Version)
	if ver == "" {
		ver = "0.7.0-dev"
	}

	httpClient := cloneWithBearer(cfg.HTTPClient, token)

	remoteClient := sdkmcp.NewClient(&sdkmcp.Implementation{
		Name:    "anitrace-cli-bridge",
		Version: ver,
	}, nil)

	remoteSession, err := remoteClient.Connect(ctx, &sdkmcp.StreamableClientTransport{
		Endpoint:             endpoint,
		HTTPClient:           httpClient,
		DisableStandaloneSSE: true,
	}, nil)
	if err != nil {
		return fmt.Errorf("connect remote MCP %s: %w", endpoint, err)
	}
	defer func() { _ = remoteSession.Close() }()

	toolsRes, err := remoteSession.ListTools(ctx, nil)
	if err != nil {
		return fmt.Errorf("list remote MCP tools: %w", err)
	}

	localServer := sdkmcp.NewServer(&sdkmcp.Implementation{
		Name:    "anitrace-mcp-stdio",
		Version: ver,
	}, nil)

	for _, tool := range toolsRes.Tools {
		t := tool
		toolName := t.Name
		localServer.AddTool(t, func(callCtx context.Context, req *sdkmcp.CallToolRequest) (*sdkmcp.CallToolResult, error) {
			var args any
			if req != nil && req.Params != nil && len(req.Params.Arguments) > 0 {
				var decoded any
				if err := json.Unmarshal(req.Params.Arguments, &decoded); err != nil {
					return nil, fmt.Errorf("decode arguments for %s: %w", toolName, err)
				}
				args = decoded
			}
			return remoteSession.CallTool(callCtx, &sdkmcp.CallToolParams{
				Name:      toolName,
				Arguments: args,
			})
		})
	}

	if err := localServer.Run(ctx, serverTransport); err != nil && !errors.Is(err, context.Canceled) {
		return err
	}
	return nil
}

func buildMCPEndpoint(rawBase string) (string, error) {
	trimmed := strings.TrimSpace(rawBase)
	if trimmed == "" {
		return "", errors.New("AniTrace server URL is required (set ANITRACE_URL or --url)")
	}
	u, err := url.Parse(trimmed)
	if err != nil || u.Host == "" || (u.Scheme != "http" && u.Scheme != "https") {
		return "", fmt.Errorf("invalid AniTrace URL %q (must start with http:// or https://)", trimmed)
	}
	base := strings.TrimRight(trimmed, "/")
	if strings.HasSuffix(base, "/mcp") {
		return base, nil
	}
	return base + "/mcp", nil
}

func cloneWithBearer(base *http.Client, token string) *http.Client {
	if base == nil {
		return &http.Client{
			Timeout:   60 * time.Second,
			Transport: &bearerRoundTripper{token: token},
		}
	}
	cp := *base
	cp.Transport = &bearerRoundTripper{
		base:  base.Transport,
		token: token,
	}
	return &cp
}
