package cli

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"text/tabwriter"

	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	mcpserver "github.com/ogas1024/anitrace/internal/transport/mcp"
)

// Runner executes AniTrace remote CLI and container admin subcommands.
type Runner struct {
	Stdin      io.Reader
	Stdout     io.Writer
	Stderr     io.Writer
	Env        func(string) string
	HTTPClient *http.Client
	Version    string
}

func (r *Runner) stdin() io.Reader {
	if r.Stdin != nil {
		return r.Stdin
	}
	return os.Stdin
}

func (r *Runner) stdout() io.Writer {
	if r.Stdout != nil {
		return r.Stdout
	}
	return os.Stdout
}

func (r *Runner) stderr() io.Writer {
	if r.Stderr != nil {
		return r.Stderr
	}
	return os.Stderr
}

func (r *Runner) env(key string) string {
	if r.Env != nil {
		return r.Env(key)
	}
	return os.Getenv(key)
}

// Run dispatches a CLI subcommand (`works`, `footprints`, `sync`, `export`, `mcp`, `admin`).
func (r *Runner) Run(ctx context.Context, args []string) error {
	if len(args) == 0 {
		return r.printHelp()
	}
	switch args[0] {
	case "works":
		return r.runWorks(ctx, args[1:])
	case "footprints":
		return r.runFootprints(ctx, args[1:])
	case "sync":
		return r.runSync(ctx, args[1:])
	case "export":
		return r.runExport(ctx, args[1:])
	case "mcp":
		return r.runMCP(ctx, args[1:])
	case "admin":
		return r.runAdmin(ctx, args[1:])
	case "help", "-h", "--help":
		return r.printHelp()
	default:
		return fmt.Errorf("unknown subcommand %q (run 'anitrace help' for usage)", args[0])
	}
}

func (r *Runner) printHelp() error {
	_, err := fmt.Fprint(r.stdout(), `AniTrace CLI & Server

Usage:
  anitrace serve [flags]                                   Start HTTP server, /mcp, and worker queue
  anitrace openapi [--out openapi/openapi.json]            Export OpenAPI 3.1 contract
  anitrace works list [--status S] [--media M] [--q Q]     List collected works (e.g. --media missing)
  anitrace works get <work-id> [--refresh-episodes]        Show work detail, episodes, resource, bindings
  anitrace works set-status <work-id> <status>             Update work collection status
  anitrace works resource get <work-id>                    Show saved resource note
  anitrace works resource set <work-id> [flags]            Replace saved resource note & tags
  anitrace works resource inspect (--source-url U|--title T) Parse title or URL into 8 draft tags
  anitrace footprints [--year Y] [--month M] [--work-id W] List folded watching footprints & summary
  anitrace sync [--target all|bangumi|emby|emby-watch]     Enqueue background sync job(s)
  anitrace export [--out backup.json]                      Export full versioned JSON backup
  anitrace mcp --stdio                                     Run local Stdio MCP bridge to remote /mcp
  anitrace admin reset-password [--db PATH] [flags]        Reset admin password directly in local SQLite
  anitrace admin reindex [--db PATH]                       Rebuild works_fts trigram search index
  anitrace version                                         Print binary version

Remote commands read ANITRACE_URL and ANITRACE_TOKEN (overridable via --url and --token).
`)
	return err
}

func (r *Runner) newFlagSet(name string) *flag.FlagSet {
	fs := flag.NewFlagSet(name, flag.ContinueOnError)
	fs.SetOutput(r.stderr())
	return fs
}

type remoteFlags struct {
	url   *string
	token *string
	json  *bool
}

func (r *Runner) bindRemoteFlags(fs *flag.FlagSet, includeJSON bool) remoteFlags {
	rf := remoteFlags{
		url:   fs.String("url", r.env("ANITRACE_URL"), "AniTrace server URL (default ANITRACE_URL)"),
		token: fs.String("token", r.env("ANITRACE_TOKEN"), "AniTrace Bearer API token (default ANITRACE_TOKEN)"),
	}
	if includeJSON {
		rf.json = fs.Bool("json", false, "Output raw JSON")
	}
	return rf
}

func (r *Runner) remoteClient(rf remoteFlags) (*Client, error) {
	return NewClient(*rf.url, *rf.token, r.HTTPClient)
}

func (r *Runner) writeJSON(v any) error {
	enc := json.NewEncoder(r.stdout())
	enc.SetIndent("", "  ")
	return enc.Encode(v)
}

// --- works ---

func (r *Runner) runWorks(ctx context.Context, args []string) error {
	if len(args) == 0 {
		return errors.New("works requires a subcommand: list, get, set-status, resource")
	}
	switch args[0] {
	case "list":
		return r.runWorksList(ctx, args[1:])
	case "get":
		return r.runWorksGet(ctx, args[1:])
	case "set-status":
		return r.runWorksSetStatus(ctx, args[1:])
	case "resource":
		return r.runWorksResource(ctx, args[1:])
	default:
		return fmt.Errorf("unknown works subcommand %q (supported: list, get, set-status, resource)", args[0])
	}
}

func (r *Runner) runWorksList(ctx context.Context, args []string) error {
	fs := r.newFlagSet("works list")
	rf := r.bindRemoteFlags(fs, true)
	status := fs.String("status", "", "Filter by collection status (wish, watching, completed, on_hold, dropped)")
	media := fs.String("media", "", "Filter by Emby media status (in_library, missing, ambiguous, unknown)")
	query := fs.String("q", "", "Local search query")
	page := fs.Int("page", 1, "1-based page number")
	pageSize := fs.Int("page-size", 24, "Items per page (1-100)")
	if err := parseFlagsFlexible(fs, args); err != nil {
		return err
	}

	client, err := r.remoteClient(rf)
	if err != nil {
		return err
	}
	res, err := client.ListWorks(ctx, ListWorksQuery{
		Status:      *status,
		MediaStatus: *media,
		Query:       *query,
		Page:        *page,
		PageSize:    *pageSize,
	})
	if err != nil {
		return err
	}
	if *rf.json {
		return r.writeJSON(res)
	}

	tw := tabwriter.NewWriter(r.stdout(), 0, 2, 2, ' ', 0)
	_, _ = fmt.Fprintln(tw, "ID\tSUBJECT\tSTATUS\tMEDIA\tPROGRESS\tTITLE")
	for _, w := range res.Items {
		st := "-"
		if w.Status != nil {
			st = string(*w.Status)
		}
		title := w.NameCN
		if strings.TrimSpace(title) == "" {
			title = w.Name
		}
		_, _ = fmt.Fprintf(tw, "%s\t%d\t%s\t%s\t%d/%d\t%s\n",
			w.ID, w.BangumiSubjectID, st, w.MediaStatus, w.WatchedEpisodes, w.TotalEpisodes, title)
	}
	if err := tw.Flush(); err != nil {
		return err
	}
	_, err = fmt.Fprintf(r.stdout(), "Total: %d (page %d, page_size %d)\n", res.Total, res.Page, res.PageSize)
	return err
}

func (r *Runner) runWorksGet(ctx context.Context, args []string) error {
	fs := r.newFlagSet("works get")
	rf := r.bindRemoteFlags(fs, true)
	refresh := fs.Bool("refresh-episodes", false, "Refresh episodes from Bangumi")
	if err := parseFlagsFlexible(fs, args); err != nil {
		return err
	}
	if fs.NArg() != 1 {
		return errors.New("usage: anitrace works get <work-id> [--refresh-episodes] [--json]")
	}

	client, err := r.remoteClient(rf)
	if err != nil {
		return err
	}
	detail, err := client.GetWorkDetail(ctx, fs.Arg(0), *refresh)
	if err != nil {
		return err
	}
	if *rf.json {
		return r.writeJSON(detail)
	}

	title := detail.Work.NameCN
	if title == "" {
		title = detail.Work.Name
	}
	st := "-"
	if detail.Work.Status != nil {
		st = string(*detail.Work.Status)
	}
	_, _ = fmt.Fprintf(r.stdout(), "%s (%s)\n", title, detail.Work.ID)
	_, _ = fmt.Fprintf(r.stdout(), "Bangumi: %d | Status: %s | Media: %s | Progress: %d/%d\n",
		detail.Work.BangumiSubjectID, st, detail.Work.MediaStatus, detail.MainEpisodesWatched, detail.MainEpisodesTotal)
	if detail.Resource.SourceURL != nil {
		_, _ = fmt.Fprintf(r.stdout(), "Resource URL: %s\n", *detail.Resource.SourceURL)
	}
	if detail.Resource.Note != "" {
		_, _ = fmt.Fprintf(r.stdout(), "Resource Note: %s\n", detail.Resource.Note)
	}
	_, err = fmt.Fprintf(r.stdout(), "Bindings: %d | Episodes: %d\n", len(detail.MediaBindings), len(detail.Episodes))
	return err
}

func (r *Runner) runWorksSetStatus(ctx context.Context, args []string) error {
	fs := r.newFlagSet("works set-status")
	rf := r.bindRemoteFlags(fs, true)
	if err := parseFlagsFlexible(fs, args); err != nil {
		return err
	}
	if fs.NArg() != 2 {
		return errors.New("usage: anitrace works set-status <work-id> <wish|watching|completed|on_hold|dropped>")
	}

	client, err := r.remoteClient(rf)
	if err != nil {
		return err
	}
	work, err := client.SetWorkStatus(ctx, fs.Arg(0), domain.CollectionStatus(fs.Arg(1)))
	if err != nil {
		return err
	}
	if *rf.json {
		return r.writeJSON(work)
	}
	st := ""
	if work.Status != nil {
		st = string(*work.Status)
	}
	_, err = fmt.Fprintf(r.stdout(), "Updated %s status -> %s\n", work.ID, st)
	return err
}

func (r *Runner) runWorksResource(ctx context.Context, args []string) error {
	if len(args) == 0 {
		return errors.New("works resource requires a subcommand: get, set, inspect")
	}
	switch args[0] {
	case "get":
		fs := r.newFlagSet("works resource get")
		rf := r.bindRemoteFlags(fs, true)
		if err := parseFlagsFlexible(fs, args[1:]); err != nil {
			return err
		}
		if fs.NArg() != 1 {
			return errors.New("usage: anitrace works resource get <work-id> [--json]")
		}
		client, err := r.remoteClient(rf)
		if err != nil {
			return err
		}
		note, err := client.GetWorkResource(ctx, fs.Arg(0))
		if err != nil {
			return err
		}
		if *rf.json {
			return r.writeJSON(note)
		}
		return r.writeJSON(note)

	case "set":
		fs := r.newFlagSet("works resource set")
		rf := r.bindRemoteFlags(fs, true)
		sourceURL := fs.String("source-url", "", "Resource source HTTP(S) URL")
		sourceTitle := fs.String("source-title", "", "Original release title")
		noteText := fs.String("note", "", "Free-text resource note")
		tagsJSON := fs.String("tags-json", "", "JSON-encoded 8-field resource tags object")
		if err := parseFlagsFlexible(fs, args[1:]); err != nil {
			return err
		}
		if fs.NArg() != 1 {
			return errors.New("usage: anitrace works resource set <work-id> [--source-url U] [--source-title T] [--note N] [--tags-json JSON]")
		}

		payload := ReplaceResourcePayload{
			Note: *noteText,
		}
		if strings.TrimSpace(*sourceURL) != "" {
			u := strings.TrimSpace(*sourceURL)
			payload.SourceURL = &u
		}
		if strings.TrimSpace(*sourceTitle) != "" {
			t := *sourceTitle
			payload.SourceTitle = &t
		}
		if strings.TrimSpace(*tagsJSON) != "" {
			var tags domain.ResourceTags
			if err := json.Unmarshal([]byte(*tagsJSON), &tags); err != nil {
				return fmt.Errorf("parse --tags-json: %w", err)
			}
			payload.Tags = &tags
		}

		client, err := r.remoteClient(rf)
		if err != nil {
			return err
		}
		saved, err := client.ReplaceWorkResource(ctx, fs.Arg(0), payload)
		if err != nil {
			return err
		}
		return r.writeJSON(saved)

	case "inspect":
		fs := r.newFlagSet("works resource inspect")
		rf := r.bindRemoteFlags(fs, true)
		sourceURL := fs.String("source-url", "", "Supported dmhy/Mikan/Nyaa URL")
		title := fs.String("title", "", "Raw release title to parse offline")
		if err := parseFlagsFlexible(fs, args[1:]); err != nil {
			return err
		}
		var uPtr, tPtr *string
		if strings.TrimSpace(*sourceURL) != "" {
			v := strings.TrimSpace(*sourceURL)
			uPtr = &v
		}
		if strings.TrimSpace(*title) != "" {
			v := *title
			tPtr = &v
		}
		if (uPtr == nil) == (tPtr == nil) {
			return errors.New("specify exactly one of --source-url or --title")
		}
		client, err := r.remoteClient(rf)
		if err != nil {
			return err
		}
		res, err := client.InspectResource(ctx, uPtr, tPtr)
		if err != nil {
			return err
		}
		return r.writeJSON(res)

	default:
		return fmt.Errorf("unknown works resource subcommand %q (supported: get, set, inspect)", args[0])
	}
}

// --- footprints ---

func (r *Runner) runFootprints(ctx context.Context, args []string) error {
	fs := r.newFlagSet("footprints")
	rf := r.bindRemoteFlags(fs, true)
	year := fs.Int("year", 0, "Filter by calendar year (e.g. 2026)")
	month := fs.Int("month", 0, "Filter by month 1-12 (requires --year)")
	workID := fs.String("work-id", "", "Filter by work ID")
	if err := parseFlagsFlexible(fs, args); err != nil {
		return err
	}

	client, err := r.remoteClient(rf)
	if err != nil {
		return err
	}
	timeline, err := client.ListFootprints(ctx, *year, *month, *workID)
	if err != nil {
		return err
	}
	if *rf.json {
		return r.writeJSON(timeline)
	}

	if timeline.Summary != nil {
		_, _ = fmt.Fprintf(r.stdout(), "Summary %d: %d works completed, %d episodes watched, %d active days\n",
			timeline.Summary.Year, timeline.Summary.WorksCompleted, timeline.Summary.EpisodesWatched, timeline.Summary.ActiveDays)
	}
	tw := tabwriter.NewWriter(r.stdout(), 0, 2, 2, ' ', 0)
	_, _ = fmt.Fprintln(tw, "DATE\tWORK\tSUMMARY")
	for _, g := range timeline.Groups {
		title := g.WorkNameCN
		if strings.TrimSpace(title) == "" {
			title = g.WorkName
		}
		_, _ = fmt.Fprintf(tw, "%s\t%s\t%s\n", g.OccurredDate, title, g.Summary)
	}
	return tw.Flush()
}

// --- sync ---

func (r *Runner) runSync(ctx context.Context, args []string) error {
	fs := r.newFlagSet("sync")
	rf := r.bindRemoteFlags(fs, true)
	target := fs.String("target", "all", "Sync target: all, bangumi, emby, or emby-watch")
	if err := parseFlagsFlexible(fs, args); err != nil {
		return err
	}

	client, err := r.remoteClient(rf)
	if err != nil {
		return err
	}

	type syncResult struct {
		Jobs    []domain.JobInfo `json:"jobs"`
		Skipped []string         `json:"skipped,omitempty"`
	}
	res := syncResult{Jobs: []domain.JobInfo{}}

	switch strings.ToLower(strings.TrimSpace(*target)) {
	case "bangumi":
		job, err := client.TriggerBangumiSync(ctx)
		if err != nil {
			return err
		}
		res.Jobs = append(res.Jobs, job)
	case "emby":
		job, err := client.TriggerEmbySync(ctx)
		if err != nil {
			return err
		}
		res.Jobs = append(res.Jobs, job)
	case "emby-watch", "emby_watch":
		job, err := client.TriggerEmbyWatchPoll(ctx)
		if err != nil {
			return err
		}
		res.Jobs = append(res.Jobs, job)
	case "all", "":
		bgm, err := client.GetBangumiStatus(ctx)
		if err != nil {
			return err
		}
		if bgm.Connected {
			job, err := client.TriggerBangumiSync(ctx)
			if err != nil {
				return err
			}
			res.Jobs = append(res.Jobs, job)
		} else {
			res.Skipped = append(res.Skipped, "bangumi (not connected)")
		}

		embySt, err := client.GetEmbyStatus(ctx)
		if err != nil {
			return err
		}
		if embySt.Connected {
			job, err := client.TriggerEmbySync(ctx)
			if err != nil {
				return err
			}
			res.Jobs = append(res.Jobs, job)
			if embySt.WatchSyncEnabled {
				wjob, err := client.TriggerEmbyWatchPoll(ctx)
				if err != nil {
					return err
				}
				res.Jobs = append(res.Jobs, wjob)
			} else {
				res.Skipped = append(res.Skipped, "emby-watch (disabled)")
			}
		} else {
			res.Skipped = append(res.Skipped, "emby (not connected)")
		}
		if len(res.Jobs) == 0 {
			return errors.New("no configured integrations available to sync")
		}
	default:
		return fmt.Errorf("unsupported --target %q (expected all, bangumi, emby, or emby-watch)", *target)
	}

	if *rf.json {
		return r.writeJSON(res)
	}
	for _, j := range res.Jobs {
		_, _ = fmt.Fprintf(r.stdout(), "Enqueued %s (%s) state=%s\n", j.Kind, j.ID, j.State)
	}
	for _, s := range res.Skipped {
		_, _ = fmt.Fprintf(r.stdout(), "Skipped %s\n", s)
	}
	return nil
}

// --- export ---

func (r *Runner) runExport(ctx context.Context, args []string) error {
	fs := r.newFlagSet("export")
	rf := r.bindRemoteFlags(fs, false)
	outPath := fs.String("out", "", "Output JSON file path (defaults to stdout)")
	if err := parseFlagsFlexible(fs, args); err != nil {
		return err
	}

	client, err := r.remoteClient(rf)
	if err != nil {
		return err
	}
	doc, err := client.ExportBackup(ctx)
	if err != nil {
		return err
	}

	raw, err := json.MarshalIndent(doc, "", "  ")
	if err != nil {
		return fmt.Errorf("marshal backup json: %w", err)
	}
	raw = append(raw, '\n')

	target := strings.TrimSpace(*outPath)
	if target == "" {
		_, err = r.stdout().Write(raw)
		return err
	}
	if err := os.MkdirAll(filepath.Dir(target), 0o750); err != nil {
		return fmt.Errorf("create output directory: %w", err)
	}
	if err := os.WriteFile(target, raw, 0o600); err != nil {
		return fmt.Errorf("write backup file: %w", err)
	}
	_, err = fmt.Fprintf(r.stdout(), "Exported %d works, %d episodes, %d resource notes, %d bindings, %d footprints to %s\n",
		len(doc.Works), len(doc.Episodes), len(doc.ResourceNotes), len(doc.MediaBindings), len(doc.Footprints), target)
	return err
}

// --- mcp ---

func (r *Runner) runMCP(ctx context.Context, args []string) error {
	fs := r.newFlagSet("mcp")
	rf := r.bindRemoteFlags(fs, false)
	stdio := fs.Bool("stdio", false, "Run local Stdio MCP bridge forwarding to remote /mcp")
	if err := parseFlagsFlexible(fs, args); err != nil {
		return err
	}
	if !*stdio {
		return errors.New("specify --stdio to run the local Stdio MCP bridge (usage: anitrace mcp --stdio)")
	}
	return mcpserver.RunStdioBridge(ctx, mcpserver.BridgeConfig{
		BaseURL:    *rf.url,
		Token:      *rf.token,
		Version:    r.Version,
		HTTPClient: r.HTTPClient,
	})
}

// --- admin (local SQLite container ops) ---

func (r *Runner) runAdmin(ctx context.Context, args []string) error {
	if len(args) == 0 {
		return errors.New("admin requires a subcommand: reset-password, reindex")
	}
	defaultDB := strings.TrimSpace(r.env("ANITRACE_DB_PATH"))
	if defaultDB == "" {
		defaultDB = "./data/anitrace.db"
	}

	switch args[0] {
	case "reset-password":
		fs := r.newFlagSet("admin reset-password")
		dbPath := fs.String("db", defaultDB, "SQLite database path")
		username := fs.String("username", "", "Admin username (defaults to the sole admin account)")
		password := fs.String("password", "", "New password (8-128 characters)")
		passwordStdin := fs.Bool("password-stdin", false, "Read new password from stdin")
		if err := parseFlagsFlexible(fs, args[1:]); err != nil {
			return err
		}

		newPass := *password
		if *passwordStdin {
			data, err := io.ReadAll(io.LimitReader(r.stdin(), 1024))
			if err != nil {
				return fmt.Errorf("read password from stdin: %w", err)
			}
			newPass = strings.TrimRight(string(data), "\r\n")
		}
		if newPass == "" {
			return errors.New("new password is required (use --password or --password-stdin)")
		}

		st, err := store.Open(ctx, *dbPath)
		if err != nil {
			return fmt.Errorf("open store: %w", err)
		}
		defer func() { _ = st.Close() }()

		authSvc := core.NewAuthService(st, core.AuthOptions{})
		resetUser, err := authSvc.AdminResetPassword(ctx, *username, newPass)
		if err != nil {
			return err
		}
		_, err = fmt.Fprintf(r.stdout(), "Password reset for admin user %q; all existing sessions revoked.\n", resetUser)
		return err

	case "reindex":
		fs := r.newFlagSet("admin reindex")
		dbPath := fs.String("db", defaultDB, "SQLite database path")
		if err := parseFlagsFlexible(fs, args[1:]); err != nil {
			return err
		}

		st, err := store.Open(ctx, *dbPath)
		if err != nil {
			return fmt.Errorf("open store: %w", err)
		}
		defer func() { _ = st.Close() }()

		if err := st.RebuildWorksFTS(ctx); err != nil {
			return err
		}
		_, err = fmt.Fprintln(r.stdout(), "Rebuilt works_fts trigram search index.")
		return err

	default:
		return fmt.Errorf("unknown admin subcommand %q (supported: reset-password, reindex)", args[0])
	}
}

type isBoolFlag interface {
	IsBoolFlag() bool
}

// parseFlagsFlexible allows flags to appear either before or after positional arguments
// (e.g. `anitrace works get wrk_123 --json` works identically to `anitrace works get --json wrk_123`).
func parseFlagsFlexible(fs *flag.FlagSet, args []string) error {
	var flagArgs, posArgs []string
	for i := 0; i < len(args); i++ {
		arg := args[i]
		if arg == "--" {
			posArgs = append(posArgs, args[i+1:]...)
			break
		}
		if !strings.HasPrefix(arg, "-") || arg == "-" {
			posArgs = append(posArgs, arg)
			continue
		}
		flagArgs = append(flagArgs, arg)
		trimmed := strings.TrimLeft(arg, "-")
		if strings.Contains(trimmed, "=") {
			continue
		}
		f := fs.Lookup(trimmed)
		if f == nil {
			continue
		}
		if bf, ok := f.Value.(isBoolFlag); ok && bf.IsBoolFlag() {
			continue
		}
		if i+1 < len(args) {
			i++
			flagArgs = append(flagArgs, args[i])
		}
	}
	return fs.Parse(append(flagArgs, posArgs...))
}
