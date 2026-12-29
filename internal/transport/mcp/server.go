package mcp

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"net/url"
	"strings"

	sdkmcp "github.com/modelcontextprotocol/go-sdk/mcp"

	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
)

const sessionCookieName = "anitrace_session"

// Dependencies holds the strictly scoped services exposed via MCP.
// Auth, Settings, and Backup are intentionally excluded so MCP clients can never
// manage credentials, rotate secrets, alter passwords/tokens, or wipe/restore the database.
type Dependencies struct {
	Library    *core.LibraryService
	Footprints *core.FootprintService
	Resources  *core.ResourceService
	Emby       *core.EmbyService
	Version    string
	Logger     *slog.Logger
}

// HTTPOptions configures the /mcp Streamable HTTP endpoint.
type HTTPOptions struct {
	TrustProxy bool
}

type principalCtxKey struct{}

func principalFromContext(ctx context.Context) (domain.Principal, bool) {
	p, ok := ctx.Value(principalCtxKey{}).(domain.Principal)
	return p, ok
}

// NewHTTPHandler mounts the official Go MCP SDK Streamable HTTP endpoint with
// mandatory authentication on every request (Bearer API token or admin session).
func NewHTTPHandler(deps Dependencies, auth *core.AuthService, opts HTTPOptions) http.Handler {
	streamHandler := sdkmcp.NewStreamableHTTPHandler(func(r *http.Request) *sdkmcp.Server {
		principal, ok := principalFromContext(r.Context())
		if !ok {
			return nil
		}
		return NewServer(deps, principal)
	}, &sdkmcp.StreamableHTTPOptions{
		Stateless:                  true,
		JSONResponse:               true,
		Logger:                     deps.Logger,
		DisableLocalhostProtection: opts.TrustProxy,
	})

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if auth == nil {
			writeJSONError(w, http.StatusUnauthorized, "authentication required")
			return
		}

		principal, viaSession, err := authenticateRequest(r, auth)
		if err != nil {
			writeJSONError(w, http.StatusUnauthorized, "authentication required")
			return
		}
		if viaSession && isStateChanging(r.Method) && !isSameOrigin(r) {
			writeJSONError(w, http.StatusForbidden, "cross-origin state-changing request rejected")
			return
		}

		ctx := context.WithValue(r.Context(), principalCtxKey{}, principal)
		streamHandler.ServeHTTP(w, r.WithContext(ctx))
	})
}

func authenticateRequest(r *http.Request, auth *core.AuthService) (domain.Principal, bool, error) {
	authHeader := strings.TrimSpace(r.Header.Get("Authorization"))
	if strings.HasPrefix(strings.ToLower(authHeader), "bearer ") {
		rawToken := strings.TrimSpace(authHeader[7:])
		p, err := auth.AuthenticateBearerToken(r.Context(), rawToken)
		return p, false, err
	}
	if cookie, err := r.Cookie(sessionCookieName); err == nil && strings.TrimSpace(cookie.Value) != "" {
		p, err := auth.AuthenticateSession(r.Context(), strings.TrimSpace(cookie.Value))
		return p, true, err
	}
	return domain.Principal{}, false, domain.ErrUnauthorized
}

func isStateChanging(method string) bool {
	switch method {
	case http.MethodPost, http.MethodPut, http.MethodPatch, http.MethodDelete:
		return true
	default:
		return false
	}
}

func isSameOrigin(r *http.Request) bool {
	origin := strings.TrimSpace(r.Header.Get("Origin"))
	if origin == "" {
		return true
	}
	u, err := url.Parse(origin)
	if err != nil || u.Host == "" {
		return false
	}
	return strings.EqualFold(u.Host, r.Host)
}

func writeJSONError(w http.ResponseWriter, status int, msg string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{
		"error":  msg,
		"status": status,
	})
}

func boolPtr(v bool) *bool { return &v }

// --- Tool Input / Output Types ---

type ListWorksInput struct {
	Status      string `json:"status,omitempty" jsonschema:"Filter by collection status: wish, watching, completed, on_hold, dropped"`
	MediaStatus string `json:"media_status,omitempty" jsonschema:"Filter by Emby media status: in_library, missing, ambiguous, unknown"`
	Query       string `json:"query,omitempty" jsonschema:"Local search query matching title or Chinese title"`
	Page        int    `json:"page,omitempty" jsonschema:"1-based page number (default 1)"`
	PageSize    int    `json:"page_size,omitempty" jsonschema:"Items per page, 1-100 (default 24)"`
}

type GetWorkInput struct {
	WorkID          string `json:"work_id" jsonschema:"Work ID (e.g. wrk_...)"`
	RefreshEpisodes bool   `json:"refresh_episodes,omitempty" jsonschema:"Whether to refresh episodes from Bangumi before returning"`
}

type ListFootprintsInput struct {
	Year   int    `json:"year,omitempty" jsonschema:"Calendar year to filter and summarize (e.g. 2026)"`
	Month  int    `json:"month,omitempty" jsonschema:"Calendar month 1-12 (requires year)"`
	WorkID string `json:"work_id,omitempty" jsonschema:"Optional Work ID filter"`
}

type GetResourceNoteInput struct {
	WorkID string `json:"work_id" jsonschema:"Work ID (e.g. wrk_...)"`
}

type InspectResourceInput struct {
	SourceURL *string `json:"source_url,omitempty" jsonschema:"Public dmhy, Mikan, or Nyaa URL (mutually exclusive with title)"`
	Title     *string `json:"title,omitempty" jsonschema:"Raw release title to parse offline (mutually exclusive with source_url)"`
}

type ListJobsInput struct {
	Limit int64 `json:"limit,omitempty" jsonschema:"Maximum recent background jobs to return (1-100, default 20)"`
}

type ListJobsOutput struct {
	Jobs []domain.JobInfo `json:"jobs"`
}

type EmptyInput struct{}

type SyncStatusOutput struct {
	Bangumi domain.BangumiConfigStatus `json:"bangumi"`
	Emby    domain.EmbyConfigStatus    `json:"emby"`
	TMDB    domain.TMDBConfigStatus    `json:"tmdb"`
}

type MCPResourceTagsInput struct {
	ReleaseGroups     []string `json:"release_groups,omitempty" jsonschema:"Release group names (up to 8)"`
	Resolution        *string  `json:"resolution,omitempty" jsonschema:"Resolution such as 1080p, 2160p, 720p"`
	Source            *string  `json:"source,omitempty" jsonschema:"Media source: WebRip, WEB-DL, BDRip, Blu-ray, DVD, HDTV"`
	VideoCodec        *string  `json:"video_codec,omitempty" jsonschema:"Video codec: AVC, HEVC, AV1, VP9"`
	VideoBitDepth     *int     `json:"video_bit_depth,omitempty" jsonschema:"Video bit depth: 8, 10, or 12"`
	AudioCodecs       []string `json:"audio_codecs,omitempty" jsonschema:"Audio codecs such as AAC, FLAC, Opus"`
	SubtitleLanguages []string `json:"subtitle_languages,omitempty" jsonschema:"Subtitle languages: zh-Hans, zh-Hant, ja, en, ko"`
	SubtitleTypes     []string `json:"subtitle_types,omitempty" jsonschema:"Subtitle packaging: softsub, hardsub, external"`
}

type UpdateResourceNoteInput struct {
	WorkID      string                `json:"work_id" jsonschema:"Work ID (e.g. wrk_...)"`
	SourceURL   *string               `json:"source_url,omitempty" jsonschema:"Optional HTTP(S) source URL"`
	SourceTitle *string               `json:"source_title,omitempty" jsonschema:"Optional original release title"`
	Tags        *MCPResourceTagsInput `json:"tags,omitempty" jsonschema:"Optional 8 structured resource tags"`
	Note        string                `json:"note,omitempty" jsonschema:"Free-text personal resource note"`
}

type UpdateWorkStatusInput struct {
	WorkID string `json:"work_id" jsonschema:"Work ID (e.g. wrk_...)"`
	Status string `json:"status" jsonschema:"Target Bangumi collection status: wish, watching, completed, on_hold, dropped"`
}

type TriggerSyncInput struct {
	Target string `json:"target,omitempty" jsonschema:"Sync target: bangumi, emby, emby_watch, or all (default all)"`
}

type TriggerSyncOutput struct {
	Jobs    []domain.JobInfo `json:"jobs"`
	Skipped []string         `json:"skipped,omitempty"`
}

// NewServer builds an official MCP server bound to principal's scope.
// All write tools strictly enforce principal.CanWrite() both here and in core services.
func NewServer(deps Dependencies, principal domain.Principal) *sdkmcp.Server {
	ver := strings.TrimSpace(deps.Version)
	if ver == "" {
		ver = "0.7.0-dev"
	}
	srv := sdkmcp.NewServer(&sdkmcp.Implementation{
		Name:    "anitrace",
		Version: ver,
	}, nil)

	readOnlyAnn := &sdkmcp.ToolAnnotations{
		ReadOnlyHint:    true,
		DestructiveHint: boolPtr(false),
		IdempotentHint:  true,
		OpenWorldHint:   boolPtr(false),
	}
	readOnlyOpenWorldAnn := &sdkmcp.ToolAnnotations{
		ReadOnlyHint:    true,
		DestructiveHint: boolPtr(false),
		IdempotentHint:  true,
		OpenWorldHint:   boolPtr(true),
	}
	writeAnn := &sdkmcp.ToolAnnotations{
		ReadOnlyHint:    false,
		DestructiveHint: boolPtr(false),
		IdempotentHint:  true,
		OpenWorldHint:   boolPtr(false),
	}

	// 1. list_works
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "list_works",
		Description: "List local collected anime works with optional collection status, Emby media status (e.g. missing for 未入库), and local search query.",
		Annotations: readOnlyAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in ListWorksInput) (*sdkmcp.CallToolResult, domain.WorkListPage, error) {
		if deps.Library == nil {
			return nil, domain.WorkListPage{}, errors.New("library service unavailable")
		}
		filter := core.ListWorksFilter{
			Query:    in.Query,
			Page:     in.Page,
			PageSize: in.PageSize,
		}
		if s := strings.TrimSpace(in.Status); s != "" {
			st := domain.CollectionStatus(s)
			filter.Status = &st
		}
		if m := strings.TrimSpace(in.MediaStatus); m != "" {
			ms := domain.MediaStatus(m)
			filter.MediaStatus = &ms
		}
		page, err := deps.Library.ListWorks(ctx, filter)
		if err != nil {
			return nil, domain.WorkListPage{}, err
		}
		return nil, page, nil
	})

	// 2. get_work
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "get_work",
		Description: "Get full detail for a single anime work including cached episodes, current resource note, Emby media bindings, and watched progress.",
		Annotations: readOnlyAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in GetWorkInput) (*sdkmcp.CallToolResult, domain.WorkDetail, error) {
		if deps.Library == nil {
			return nil, domain.WorkDetail{}, errors.New("library service unavailable")
		}
		detail, err := deps.Library.GetWorkDetail(ctx, strings.TrimSpace(in.WorkID), in.RefreshEpisodes)
		if err != nil {
			return nil, domain.WorkDetail{}, err
		}
		return nil, detail, nil
	})

	// 3. list_footprints
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "list_footprints",
		Description: "Query watching footprints folded by date and work alongside annual summary counts (ideal for reviewing watching history or generating annual summaries).",
		Annotations: readOnlyAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in ListFootprintsInput) (*sdkmcp.CallToolResult, domain.FootprintTimeline, error) {
		if deps.Footprints == nil {
			return nil, domain.FootprintTimeline{}, errors.New("footprint service unavailable")
		}
		timeline, err := deps.Footprints.ListTimeline(ctx, core.FootprintFilter{
			Year:   in.Year,
			Month:  in.Month,
			WorkID: in.WorkID,
		})
		if err != nil {
			return nil, domain.FootprintTimeline{}, err
		}
		return nil, timeline, nil
	})

	// 4. get_resource_note
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "get_resource_note",
		Description: "Get the current saved resource note (source URL, original release title, 8 structured tags, and note) for a work.",
		Annotations: readOnlyAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in GetResourceNoteInput) (*sdkmcp.CallToolResult, domain.ResourceNote, error) {
		if deps.Resources == nil {
			return nil, domain.ResourceNote{}, errors.New("resource service unavailable")
		}
		note, err := deps.Resources.GetResourceNote(ctx, strings.TrimSpace(in.WorkID))
		if err != nil {
			return nil, domain.ResourceNote{}, err
		}
		return nil, note, nil
	})

	// 5. inspect_resource
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "inspect_resource",
		Description: "Parse a raw release title or fetch a single public dmhy/Mikan/Nyaa page into 8 draft resource tags without persisting anything.",
		Annotations: readOnlyOpenWorldAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in InspectResourceInput) (*sdkmcp.CallToolResult, domain.ResourceInspection, error) {
		if deps.Resources == nil {
			return nil, domain.ResourceInspection{}, errors.New("resource service unavailable")
		}
		res, err := deps.Resources.Inspect(ctx, core.InspectResourceInput{
			SourceURL: in.SourceURL,
			Title:     in.Title,
		})
		if err != nil {
			return nil, domain.ResourceInspection{}, err
		}
		return nil, res, nil
	})

	// 6. list_jobs
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "list_jobs",
		Description: "Inspect recent background worker queue jobs (Bangumi writes, Bangumi sync, Emby library sync, and Emby watch poll).",
		Annotations: readOnlyAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in ListJobsInput) (*sdkmcp.CallToolResult, ListJobsOutput, error) {
		if deps.Library == nil {
			return nil, ListJobsOutput{}, errors.New("library service unavailable")
		}
		limit := in.Limit
		if limit <= 0 {
			limit = 20
		}
		jobs, err := deps.Library.ListRecentJobs(ctx, limit)
		if err != nil {
			return nil, ListJobsOutput{}, err
		}
		return nil, ListJobsOutput{Jobs: jobs}, nil
	})

	// 7. get_sync_status
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "get_sync_status",
		Description: "Get non-secret integration connection and sync status for Bangumi, Emby, and optional TMDB.",
		Annotations: readOnlyAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, _ EmptyInput) (*sdkmcp.CallToolResult, SyncStatusOutput, error) {
		var out SyncStatusOutput
		if deps.Library != nil {
			bgm, err := deps.Library.GetBangumiStatus(ctx)
			if err != nil {
				return nil, SyncStatusOutput{}, err
			}
			out.Bangumi = bgm
		}
		if deps.Emby != nil {
			embySt, err := deps.Emby.GetEmbyStatus(ctx)
			if err != nil {
				return nil, SyncStatusOutput{}, err
			}
			embySt.WebhookSecret = ""
			out.Emby = embySt

			tmdbSt, err := deps.Emby.GetTMDBStatus(ctx)
			if err != nil {
				return nil, SyncStatusOutput{}, err
			}
			out.TMDB = tmdbSt
		}
		return nil, out, nil
	})

	// 8. update_resource_note (read_write required)
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "update_resource_note",
		Description: "Replace the saved resource note (source URL, release title, 8 structured tags, and note) for a work. Requires read_write scope.",
		Annotations: writeAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in UpdateResourceNoteInput) (*sdkmcp.CallToolResult, domain.ResourceNote, error) {
		if !principal.CanWrite() {
			return nil, domain.ResourceNote{}, fmt.Errorf("%w: read_write token scope required", domain.ErrForbidden)
		}
		if deps.Resources == nil {
			return nil, domain.ResourceNote{}, errors.New("resource service unavailable")
		}
		var tags *domain.ResourceTags
		if in.Tags != nil {
			t := domain.ResourceTags{
				ReleaseGroups:     in.Tags.ReleaseGroups,
				Resolution:        in.Tags.Resolution,
				Source:            in.Tags.Source,
				VideoCodec:        in.Tags.VideoCodec,
				VideoBitDepth:     in.Tags.VideoBitDepth,
				AudioCodecs:       in.Tags.AudioCodecs,
				SubtitleLanguages: in.Tags.SubtitleLanguages,
				SubtitleTypes:     in.Tags.SubtitleTypes,
			}
			tags = &t
		}
		note, err := deps.Resources.ReplaceResourceNote(ctx, principal, strings.TrimSpace(in.WorkID), core.ReplaceResourceInput{
			SourceURL:   in.SourceURL,
			SourceTitle: in.SourceTitle,
			Tags:        tags,
			Note:        in.Note,
		})
		if err != nil {
			return nil, domain.ResourceNote{}, err
		}
		return nil, note, nil
	})

	// 9. update_work_status (read_write required)
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "update_work_status",
		Description: "Optimistically update a work's Bangumi collection status (wish, watching, completed, on_hold, dropped) and enqueue Bangumi sync. Requires read_write scope.",
		Annotations: writeAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in UpdateWorkStatusInput) (*sdkmcp.CallToolResult, domain.Work, error) {
		if !principal.CanWrite() {
			return nil, domain.Work{}, fmt.Errorf("%w: read_write token scope required", domain.ErrForbidden)
		}
		if deps.Library == nil {
			return nil, domain.Work{}, errors.New("library service unavailable")
		}
		work, err := deps.Library.SetWorkStatus(ctx, principal, strings.TrimSpace(in.WorkID), domain.CollectionStatus(strings.TrimSpace(in.Status)))
		if err != nil {
			return nil, domain.Work{}, err
		}
		return nil, work, nil
	})

	// 10. trigger_sync (read_write required)
	sdkmcp.AddTool(srv, &sdkmcp.Tool{
		Name:        "trigger_sync",
		Description: "Enqueue background synchronization jobs for Bangumi, Emby library, Emby watch poll, or all configured integrations. Requires read_write scope.",
		Annotations: writeAnn,
	}, func(ctx context.Context, _ *sdkmcp.CallToolRequest, in TriggerSyncInput) (*sdkmcp.CallToolResult, TriggerSyncOutput, error) {
		if !principal.CanWrite() {
			return nil, TriggerSyncOutput{}, fmt.Errorf("%w: read_write token scope required", domain.ErrForbidden)
		}
		target := strings.ToLower(strings.TrimSpace(in.Target))
		if target == "" {
			target = "all"
		}
		out := TriggerSyncOutput{
			Jobs: []domain.JobInfo{},
		}
		switch target {
		case "bangumi":
			if deps.Library == nil {
				return nil, TriggerSyncOutput{}, errors.New("library service unavailable")
			}
			job, err := deps.Library.TriggerBangumiSync(ctx, principal)
			if err != nil {
				return nil, TriggerSyncOutput{}, err
			}
			out.Jobs = append(out.Jobs, job)
			return nil, out, nil
		case "emby":
			if deps.Emby == nil {
				return nil, TriggerSyncOutput{}, errors.New("emby service unavailable")
			}
			job, err := deps.Emby.TriggerEmbySync(ctx, principal)
			if err != nil {
				return nil, TriggerSyncOutput{}, err
			}
			out.Jobs = append(out.Jobs, job)
			return nil, out, nil
		case "emby_watch", "emby-watch":
			if deps.Emby == nil {
				return nil, TriggerSyncOutput{}, errors.New("emby service unavailable")
			}
			job, err := deps.Emby.TriggerEmbyWatchPoll(ctx, principal)
			if err != nil {
				return nil, TriggerSyncOutput{}, err
			}
			out.Jobs = append(out.Jobs, job)
			return nil, out, nil
		case "all":
			if deps.Library != nil {
				st, err := deps.Library.GetBangumiStatus(ctx)
				if err != nil {
					return nil, TriggerSyncOutput{}, err
				}
				if st.Connected {
					job, err := deps.Library.TriggerBangumiSync(ctx, principal)
					if err != nil {
						return nil, TriggerSyncOutput{}, err
					}
					out.Jobs = append(out.Jobs, job)
				} else {
					out.Skipped = append(out.Skipped, "bangumi (not connected)")
				}
			}
			if deps.Emby != nil {
				st, err := deps.Emby.GetEmbyStatus(ctx)
				if err != nil {
					return nil, TriggerSyncOutput{}, err
				}
				if st.Connected {
					job, err := deps.Emby.TriggerEmbySync(ctx, principal)
					if err != nil {
						return nil, TriggerSyncOutput{}, err
					}
					out.Jobs = append(out.Jobs, job)
					if st.WatchSyncEnabled {
						wjob, err := deps.Emby.TriggerEmbyWatchPoll(ctx, principal)
						if err != nil {
							return nil, TriggerSyncOutput{}, err
						}
						out.Jobs = append(out.Jobs, wjob)
					} else {
						out.Skipped = append(out.Skipped, "emby_watch (watch sync disabled)")
					}
				} else {
					out.Skipped = append(out.Skipped, "emby (not connected)")
				}
			}
			if len(out.Jobs) == 0 {
				return nil, TriggerSyncOutput{}, fmt.Errorf("%w: no configured integrations available to sync", domain.ErrInvalidArgument)
			}
			return nil, out, nil
		default:
			return nil, TriggerSyncOutput{}, fmt.Errorf("%w: unsupported sync target %q (expected bangumi, emby, emby_watch, or all)", domain.ErrInvalidArgument, in.Target)
		}
	})

	return srv
}
