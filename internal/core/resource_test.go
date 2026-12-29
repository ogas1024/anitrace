package core_test

import (
	"context"
	"errors"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

type fakeScraper struct {
	fetchFn func(ctx context.Context, rawURL string) (string, error)
}

func (f *fakeScraper) FetchTitle(ctx context.Context, rawURL string) (string, error) {
	return f.fetchFn(ctx, rawURL)
}

func newTestResourceEnv(t *testing.T, scraperFactory core.ResourceScraperFactory) (*core.SettingsService, *core.ResourceService, string) {
	t.Helper()
	ctx := context.Background()
	st, err := store.Open(ctx, filepath.Join(t.TempDir(), "resource.db"))
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("resource-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox() error = %v", err)
	}

	now := time.Date(2026, 10, 25, 12, 0, 0, 0, time.UTC)
	settingsSvc := core.NewSettingsService(st, box)
	resSvc := core.NewResourceService(st, settingsSvc, core.ResourceOptions{
		ScraperFactory: scraperFactory,
		Now:            func() time.Time { return now },
	})

	workID := domain.NewID(domain.PrefixWork)
	nowStr := now.Format(time.RFC3339Nano)
	status := string(domain.StatusWatching)
	err = st.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		_, err := q.UpsertWorkFromBangumi(ctx, sqlcgen.UpsertWorkFromBangumiParams{
			ID:               workID,
			BangumiSubjectID: 400602,
			Name:             "Grand Blue S3",
			NameCn:           "碧蓝之海 第三季",
			Status:           &status,
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		})
		return err
	})
	if err != nil {
		t.Fatalf("seed work error = %v", err)
	}

	return settingsSvc, resSvc, workID
}

func strPtr(s string) *string { return &s }

func TestResourceInspectModesAndProxyWiring(t *testing.T) {
	t.Parallel()
	ctx := context.Background()

	const title = "[LoliHouse] 碧蓝之海 第三季 / Grand Blue S3 - 12 [WebRip 1080p HEVC-10bit AAC][简繁内封字幕]"
	const dmhyURL = "https://dmhy.org/topics/view/727597_LoliHouse_Grand_Blue_S3_-_12_WebRip_1080p_HEVC-10bit_AAC_END.html"

	var receivedProxies []domain.OutboundProxyConfig
	var fetchedURLs []string

	settingsSvc, resSvc, _ := newTestResourceEnv(t, func(proxy domain.OutboundProxyConfig) (core.ResourceScraper, error) {
		receivedProxies = append(receivedProxies, proxy)
		return &fakeScraper{
			fetchFn: func(_ context.Context, rawURL string) (string, error) {
				fetchedURLs = append(fetchedURLs, rawURL)
				return title, nil
			},
		}, nil
	})

	// Configure scraper-specific outbound proxy.
	admin := domain.Principal{Kind: "session", UserID: "usr_1", Username: "admin", Scope: domain.ScopeReadWrite}
	proxyURL := "http://proxy.internal:8080"
	useScraper := true
	useBangumi := false
	if _, err := settingsSvc.UpdateSettings(ctx, admin, core.UpdateSettingsInput{
		ProxyURL:      &proxyURL,
		UseForScraper: &useScraper,
		UseForBangumi: &useBangumi,
	}); err != nil {
		t.Fatalf("UpdateSettings() error = %v", err)
	}

	// 1. Title-only inspect never calls scraper factory.
	fromTitle, err := resSvc.Inspect(ctx, core.InspectResourceInput{Title: strPtr(title)})
	if err != nil {
		t.Fatalf("Inspect(title) error = %v", err)
	}
	if len(receivedProxies) != 0 || len(fetchedURLs) != 0 {
		t.Fatalf("title inspect unexpectedly touched scraper")
	}

	// 2. Unknown site returns ErrSourceUnsupported without touching scraper factory.
	if _, err := resSvc.Inspect(ctx, core.InspectResourceInput{SourceURL: strPtr("https://unknown.example/item/1")}); !errors.Is(err, domain.ErrSourceUnsupported) {
		t.Fatalf("Inspect(unknown) err = %v, want ErrSourceUnsupported", err)
	}
	if len(receivedProxies) != 0 {
		t.Fatalf("unknown site unexpectedly invoked scraper factory")
	}

	// 3. Invalid path on supported site returns ErrValidation without touching scraper factory.
	if _, err := resSvc.Inspect(ctx, core.InspectResourceInput{SourceURL: strPtr("https://nyaa.si/user/subsplease")}); !errors.Is(err, domain.ErrValidation) {
		t.Fatalf("Inspect(bad nyaa path) err = %v, want ErrValidation", err)
	}
	if len(receivedProxies) != 0 {
		t.Fatalf("invalid path unexpectedly invoked scraper factory")
	}

	// 4. Both or neither input rejected with ErrValidation.
	if _, err := resSvc.Inspect(ctx, core.InspectResourceInput{}); !errors.Is(err, domain.ErrValidation) {
		t.Fatalf("Inspect(empty) err = %v, want ErrValidation", err)
	}
	if _, err := resSvc.Inspect(ctx, core.InspectResourceInput{Title: strPtr(title), SourceURL: strPtr(dmhyURL)}); !errors.Is(err, domain.ErrValidation) {
		t.Fatalf("Inspect(both) err = %v, want ErrValidation", err)
	}

	// 5. Supported URL fetches title using scraper proxy and produces identical result to title-only inspect.
	fromURL, err := resSvc.Inspect(ctx, core.InspectResourceInput{SourceURL: strPtr(dmhyURL)})
	if err != nil {
		t.Fatalf("Inspect(dmhyURL) error = %v", err)
	}
	if !reflect.DeepEqual(fromURL, fromTitle) {
		t.Fatalf("URL inspect differs from title inspect:\n url:   %+v\n title: %+v", fromURL, fromTitle)
	}
	if len(receivedProxies) != 1 || receivedProxies[0].URL != proxyURL || !receivedProxies[0].UseForScraper || receivedProxies[0].UseForBangumi {
		t.Fatalf("unexpected proxy passed to scraper: %+v", receivedProxies)
	}
	if !reflect.DeepEqual(fetchedURLs, []string{dmhyURL}) {
		t.Fatalf("fetchedURLs = %v, want [%s]", fetchedURLs, dmhyURL)
	}
}

func TestResourceReplaceManualEditsPermissionsAndValidation(t *testing.T) {
	t.Parallel()
	ctx := context.Background()

	_, resSvc, workID := newTestResourceEnv(t, nil)

	admin := domain.Principal{Kind: "session", UserID: "usr_1", Username: "admin", Scope: domain.ScopeReadWrite}
	readOnlyTok := domain.Principal{Kind: "api_token", TokenID: "tok_ro", Scope: domain.ScopeReadOnly}
	readWriteTok := domain.Principal{Kind: "api_token", TokenID: "tok_rw", Scope: domain.ScopeReadWrite}

	// Default resource is empty before any save.
	initial, err := resSvc.GetResourceNote(ctx, workID)
	if err != nil {
		t.Fatalf("GetResourceNote() error = %v", err)
	}
	if initial.SourceURL != nil || initial.SourceTitle != nil || initial.Note != "" || initial.UpdatedAt != nil {
		t.Fatalf("expected empty initial resource, got %+v", initial)
	}

	// read_only token cannot mutate resource notes.
	if _, err := resSvc.ReplaceResourceNote(ctx, readOnlyTok, workID, core.ReplaceResourceInput{
		SourceURL: strPtr("https://example.org/1"),
		Note:      "blocked",
	}); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("ReplaceResourceNote(read_only) err = %v, want ErrForbidden", err)
	}

	// Save with manual tag override contradicting the title ("1080p" in title -> user saves "720p").
	title := "[LoliHouse] Show [1080p HEVC-10bit AAC]"
	tags := domain.NewEmptyResourceTags()
	tags.ReleaseGroups = []string{"LoliHouse"}
	tags.Resolution = strPtr("720p")
	tags.VideoCodec = strPtr("HEVC")

	saved, err := resSvc.ReplaceResourceNote(ctx, readWriteTok, workID, core.ReplaceResourceInput{
		SourceURL:   strPtr("HTTPS://example.org/Release?v=1#top"),
		SourceTitle: strPtr(title),
		Tags:        &tags,
		Note:        "人工修正分辨率为 720p",
	})
	if err != nil {
		t.Fatalf("ReplaceResourceNote() error = %v", err)
	}
	if saved.SourceURL == nil || *saved.SourceURL != "https://example.org/Release?v=1#top" {
		t.Fatalf("SourceURL normalization mismatch: got %v", saved.SourceURL)
	}
	if saved.Tags.Resolution == nil || *saved.Tags.Resolution != "720p" {
		t.Fatalf("manual resolution override was lost: %+v", saved.Tags)
	}

	// Re-reading never reparses title or overwrites manual edit.
	loaded, err := resSvc.GetResourceNote(ctx, workID)
	if err != nil {
		t.Fatalf("GetResourceNote() reload error = %v", err)
	}
	if !reflect.DeepEqual(loaded, saved) {
		t.Fatalf("reloaded resource mismatch:\n got:  %+v\n want: %+v", loaded, saved)
	}

	// Invalid URLs (including embedded credentials) fail with ErrValidation, do NOT leak credentials,
	// and do NOT overwrite existing saved resource.
	badURLs := []string{
		"",
		"javascript:alert(1)",
		"file:///etc/passwd",
		"ftp://example.org/file",
		"https:example.org/path",
		"https:///example.org/path",
		"https://user:do-not-echo@example.org/item",
		"https://@example.org/item",
		"https://example.org:bad/item",
		"https://example.org/with space",
		"https://example.org/line\nbreak",
		`https://example.org/\path`,
		"https://example.org/" + strings.Repeat("x", 4096),
	}
	for _, badURL := range badURLs {
		_, err := resSvc.ReplaceResourceNote(ctx, admin, workID, core.ReplaceResourceInput{
			SourceURL: strPtr(badURL),
			Note:      "should-not-save",
		})
		if !errors.Is(err, domain.ErrValidation) {
			t.Fatalf("ReplaceResourceNote(badURL=%q) err = %v, want ErrValidation", badURL, err)
		}
		if strings.Contains(err.Error(), "do-not-echo") {
			t.Fatalf("error echoed URL secret: %v", err)
		}
	}

	// Existing saved note must remain intact after rejected writes.
	afterBad, err := resSvc.GetResourceNote(ctx, workID)
	if err != nil || !reflect.DeepEqual(afterBad, saved) {
		t.Fatalf("rejected writes corrupted saved resource: got %+v, want %+v", afterBad, saved)
	}

	// Exact max limits succeed.
	exactURL := "https://example.org/" + strings.Repeat("a", domain.MaxResourceURLLen-len("https://example.org/"))
	exactNote := strings.Repeat("字", domain.MaxResourceNoteLen)
	if _, err := resSvc.ReplaceResourceNote(ctx, admin, workID, core.ReplaceResourceInput{
		SourceURL: strPtr(exactURL),
		Note:      exactNote,
	}); err != nil {
		t.Fatalf("ReplaceResourceNote(exact max limits) error = %v", err)
	}

	// Full replacement semantics: omitting SourceTitle and Tags clears them completely.
	cleared, err := resSvc.ReplaceResourceNote(ctx, admin, workID, core.ReplaceResourceInput{
		SourceURL: nil,
		Note:      "",
	})
	if err != nil {
		t.Fatalf("ReplaceResourceNote(clear) error = %v", err)
	}
	if cleared.SourceURL != nil || cleared.SourceTitle != nil || cleared.Note != "" || !reflect.DeepEqual(cleared.Tags, domain.NewEmptyResourceTags()) {
		t.Fatalf("full replacement did not clear old title/tags: %+v", cleared)
	}

	// Unknown work ID returns ErrNotFound.
	if _, err := resSvc.GetResourceNote(ctx, "wrk_nonexistent"); !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("GetResourceNote(unknown) err = %v, want ErrNotFound", err)
	}
	if _, err := resSvc.ReplaceResourceNote(ctx, admin, "wrk_nonexistent", core.ReplaceResourceInput{Note: ""}); !errors.Is(err, domain.ErrNotFound) {
		t.Fatalf("ReplaceResourceNote(unknown) err = %v, want ErrNotFound", err)
	}
}
