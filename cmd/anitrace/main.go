package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/transport/cli"
	"github.com/ogas1024/anitrace/internal/transport/httpapi"
	"github.com/ogas1024/anitrace/internal/worker"
)

var version = "0.7.0-dev"

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintf(os.Stderr, "anitrace: %v\n", err)
		os.Exit(1)
	}
}

func run(args []string) error {
	if len(args) == 0 {
		return runServe(nil)
	}
	switch args[0] {
	case "serve":
		return runServe(args[1:])
	case "healthcheck":
		return runHealthcheck(args[1:])
	case "openapi":
		return runOpenAPI(args[1:])
	case "version", "--version", "-v":
		fmt.Println(version)
		return nil
	case "works", "footprints", "sync", "export", "mcp", "admin", "help", "-h", "--help":
		ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
		defer stop()
		runner := &cli.Runner{
			Version: version,
		}
		return runner.Run(ctx, args)
	default:
		return fmt.Errorf("unknown subcommand %q (supported: serve, healthcheck, openapi, works, footprints, sync, export, mcp, admin, version)", args[0])
	}
}

func runHealthcheck(args []string) error {
	fs := flag.NewFlagSet("healthcheck", flag.ContinueOnError)
	defaultAddr := envOrDefault("ANITRACE_ADDR", ":18080")
	defaultURL := "http://127.0.0.1" + defaultAddr + "/healthz"
	if !strings.HasPrefix(defaultAddr, ":") {
		defaultURL = "http://" + defaultAddr + "/healthz"
	}
	targetURL := fs.String("url", defaultURL, "healthz endpoint URL")
	if err := fs.Parse(args); err != nil {
		return err
	}

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, *targetURL, nil)
	if err != nil {
		return err
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return err
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("healthcheck returned status %d", resp.StatusCode)
	}
	return nil
}

func runOpenAPI(args []string) error {
	fs := flag.NewFlagSet("openapi", flag.ContinueOnError)
	outPath := fs.String("out", "", "output file path (defaults to stdout)")
	if err := fs.Parse(args); err != nil {
		return err
	}

	srv := httpapi.New(httpapi.Dependencies{}, httpapi.Config{Version: version})
	spec, err := srv.OpenAPIJSON()
	if err != nil {
		return fmt.Errorf("generate openapi spec: %w", err)
	}

	if strings.TrimSpace(*outPath) == "" {
		_, err = os.Stdout.Write(spec)
		return err
	}
	if err := os.MkdirAll(filepath.Dir(*outPath), 0o750); err != nil {
		return fmt.Errorf("create openapi directory: %w", err)
	}
	if err := os.WriteFile(*outPath, spec, 0o600); err != nil {
		return fmt.Errorf("write openapi file: %w", err)
	}
	return nil
}

func runServe(args []string) error {
	fs := flag.NewFlagSet("serve", flag.ContinueOnError)
	addr := fs.String("addr", envOrDefault("ANITRACE_ADDR", ":18080"), "HTTP listen address")
	dbPath := fs.String("db", envOrDefault("ANITRACE_DB_PATH", "./data/anitrace.db"), "SQLite database path")
	secureCookie := fs.Bool("secure-cookie", strings.EqualFold(os.Getenv("ANITRACE_SECURE_COOKIE"), "true"), "Set Secure flag on session cookies")
	trustProxy := fs.Bool("trust-proxy", strings.EqualFold(os.Getenv("ANITRACE_TRUST_PROXY"), "true"), "Trust X-Forwarded-For / X-Real-IP headers")
	if err := fs.Parse(args); err != nil {
		return err
	}

	logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
	slog.SetDefault(logger)

	box, err := crypto.NewBox(os.Getenv("ANITRACE_SECRET_KEY"))
	if err != nil {
		return err
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	st, err := store.Open(ctx, *dbPath)
	if err != nil {
		return fmt.Errorf("open store: %w", err)
	}
	defer func() { _ = st.Close() }()

	authSvc := core.NewAuthService(st, core.AuthOptions{})
	settingsSvc := core.NewSettingsService(st, box)
	queue := worker.NewQueue(st, worker.Options{Logger: logger})
	footprintSvc := core.NewFootprintService(st, nil)
	librarySvc := core.NewLibraryService(st, box, settingsSvc, queue, footprintSvc, core.LibraryOptions{
		Logger: logger,
	})
	resourceSvc := core.NewResourceService(st, settingsSvc, core.ResourceOptions{})
	embySvc := core.NewEmbyService(st, box, settingsSvc, queue, footprintSvc, core.EmbyOptions{
		Logger: logger,
	})
	backupSvc := core.NewBackupService(st, core.BackupOptions{
		AppVersion: version,
	})

	apiSrv := httpapi.New(httpapi.Dependencies{
		Health:     st,
		Auth:       authSvc,
		Settings:   settingsSvc,
		Library:    librarySvc,
		Footprints: footprintSvc,
		Resources:  resourceSvc,
		Emby:       embySvc,
		Backup:     backupSvc,
	}, httpapi.Config{
		Version:      version,
		SecureCookie: *secureCookie,
		TrustProxy:   *trustProxy,
	})

	httpSrv := &http.Server{
		Addr:              *addr,
		Handler:           apiSrv.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       30 * time.Second,
		WriteTimeout:      60 * time.Second,
		IdleTimeout:       120 * time.Second,
	}

	workerDone := make(chan struct{})
	go func() {
		defer close(workerDone)
		_ = queue.Run(ctx)
	}()

	syncDone := make(chan struct{})
	go func() {
		defer close(syncDone)
		librarySvc.RunPeriodicSync(ctx)
	}()

	embySyncDone := make(chan struct{})
	go func() {
		defer close(embySyncDone)
		embySvc.RunPeriodicSync(ctx)
	}()

	embyWatchDone := make(chan struct{})
	go func() {
		defer close(embyWatchDone)
		embySvc.RunPeriodicWatchPoll(ctx)
	}()

	errCh := make(chan error, 1)
	go func() {
		logger.Info("anitrace server listening", "addr", *addr, "version", version)
		if err := httpSrv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			errCh <- err
		}
		close(errCh)
	}()

	select {
	case <-ctx.Done():
		logger.Info("shutting down anitrace server")
	case err := <-errCh:
		if err != nil {
			return fmt.Errorf("http server error: %w", err)
		}
	}

	shutdownCtx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	if err := httpSrv.Shutdown(shutdownCtx); err != nil {
		logger.Error("http shutdown error", "err", err)
	}
	stop()
	<-workerDone
	<-syncDone
	<-embySyncDone
	<-embyWatchDone
	return nil
}

func envOrDefault(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}
