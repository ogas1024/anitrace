package core

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/ogas1024/anitrace/internal/adapter/scraper"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/resourceparse"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

// ResourceScraper abstracts single-page public title fetching for testability.
type ResourceScraper interface {
	FetchTitle(ctx context.Context, rawURL string) (string, error)
}

// ResourceScraperFactory constructs a ResourceScraper using the current outbound proxy settings.
type ResourceScraperFactory func(proxy domain.OutboundProxyConfig) (ResourceScraper, error)

// ResourceOptions tunes ResourceService dependencies.
type ResourceOptions struct {
	ScraperFactory ResourceScraperFactory
	Now            func() time.Time
}

// InspectResourceInput supplies exactly one of SourceURL or Title.
type InspectResourceInput struct {
	SourceURL *string
	Title     *string
}

// ReplaceResourceInput carries a full replacement for a work's ResourceNote.
// Omitting SourceTitle or Tags resets them to nil / empty tags (never inherits old values).
type ReplaceResourceInput struct {
	SourceURL   *string
	SourceTitle *string
	Tags        *domain.ResourceTags
	Note        string
}

// ResourceService handles resource title/URL inspection (stateless) and
// persistent ResourceNote management (full replacement, manual edits preserved).
type ResourceService struct {
	store          *store.Store
	settings       *SettingsService
	scraperFactory ResourceScraperFactory
	now            func() time.Time
}

// NewResourceService creates a ResourceService backed by st and settings.
func NewResourceService(st *store.Store, settings *SettingsService, opts ResourceOptions) *ResourceService {
	factory := opts.ScraperFactory
	if factory == nil {
		factory = func(proxy domain.OutboundProxyConfig) (ResourceScraper, error) {
			return scraper.NewClient(scraper.Options{Proxy: proxy})
		}
	}
	nowFn := opts.Now
	if nowFn == nil {
		nowFn = func() time.Time { return time.Now().UTC() }
	}
	return &ResourceService{
		store:          st,
		settings:       settings,
		scraperFactory: factory,
		now:            nowFn,
	}
}

// Inspect extracts (for supported URLs) and parses a release title into 8 structured
// tag draft suggestions and warnings without writing anything to the database.
func (s *ResourceService) Inspect(ctx context.Context, in InspectResourceInput) (domain.ResourceInspection, error) {
	hasURL := in.SourceURL != nil
	hasTitle := in.Title != nil
	if hasURL == hasTitle {
		return domain.ResourceInspection{}, fmt.Errorf("%w: supply exactly one of source_url or title", domain.ErrValidation)
	}

	if hasTitle {
		return resourceparse.ParseTitle(*in.Title)
	}

	rawURL := *in.SourceURL
	// Validate host registration & site path strictly BEFORE reading settings or making any network call.
	if _, _, err := scraper.ResolveTarget(rawURL); err != nil {
		return domain.ResourceInspection{}, err
	}

	var proxyCfg domain.OutboundProxyConfig
	if s.settings != nil {
		var err error
		proxyCfg, err = s.settings.GetDecryptedProxyConfig(ctx)
		if err != nil {
			return domain.ResourceInspection{}, err
		}
	}

	client, err := s.scraperFactory(proxyCfg)
	if err != nil {
		return domain.ResourceInspection{}, fmt.Errorf("%w: configure resource scraper: %w", domain.ErrSourceUnavailable, err)
	}

	title, err := client.FetchTitle(ctx, rawURL)
	if err != nil {
		return domain.ResourceInspection{}, err
	}

	return resourceparse.ParseTitle(title)
}

// GetResourceNote returns the saved ResourceNote for workID without reparsing or network access.
func (s *ResourceService) GetResourceNote(ctx context.Context, workID string) (domain.ResourceNote, error) {
	if _, err := s.store.Reader().GetWorkByID(ctx, workID); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.ResourceNote{}, domain.ErrNotFound
		}
		return domain.ResourceNote{}, fmt.Errorf("get work: %w", err)
	}

	row, err := s.store.Reader().GetResourceNoteByWorkID(ctx, workID)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return emptyResourceNote(), nil
		}
		return domain.ResourceNote{}, fmt.Errorf("get resource note: %w", err)
	}
	return resourceNoteRowToDomain(row), nil
}

// ReplaceResourceNote atomically replaces a work's ResourceNote in a single local transaction.
// Manual tag/title values are persisted verbatim and never reparsed or overwritten.
func (s *ResourceService) ReplaceResourceNote(ctx context.Context, principal domain.Principal, workID string, in ReplaceResourceInput) (domain.ResourceNote, error) {
	if !principal.CanWrite() {
		return domain.ResourceNote{}, domain.ErrForbidden
	}

	normalizedURL, err := validateStoredResourceURL(in.SourceURL)
	if err != nil {
		return domain.ResourceNote{}, err
	}

	if utf8.RuneCountInString(in.Note) > domain.MaxResourceNoteLen {
		return domain.ResourceNote{}, fmt.Errorf("%w: note exceeds %d characters", domain.ErrValidation, domain.MaxResourceNoteLen)
	}

	var storedTitle string
	if in.SourceTitle != nil {
		if strings.TrimSpace(*in.SourceTitle) == "" {
			return domain.ResourceNote{}, fmt.Errorf("%w: source_title cannot be blank", domain.ErrValidation)
		}
		if utf8.RuneCountInString(*in.SourceTitle) > domain.MaxResourceTitleLen {
			return domain.ResourceNote{}, fmt.Errorf("%w: source_title exceeds %d characters", domain.ErrValidation, domain.MaxResourceTitleLen)
		}
		storedTitle = *in.SourceTitle
	}

	tags := domain.NewEmptyResourceTags()
	if in.Tags != nil {
		tags = *in.Tags
	}
	if err := tags.Validate(); err != nil {
		return domain.ResourceNote{}, err
	}

	tagsJSON, err := json.Marshal(tags)
	if err != nil {
		return domain.ResourceNote{}, fmt.Errorf("marshal resource tags: %w", err)
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	var saved sqlcgen.ResourceNote
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		if _, err := q.GetWorkByID(ctx, workID); err != nil {
			if errors.Is(err, sql.ErrNoRows) {
				return domain.ErrNotFound
			}
			return fmt.Errorf("get work: %w", err)
		}
		var err error
		saved, err = q.UpsertResourceNote(ctx, sqlcgen.UpsertResourceNoteParams{
			WorkID:      workID,
			SourceUrl:   normalizedURL,
			SourceTitle: storedTitle,
			TagsJson:    string(tagsJSON),
			Note:        in.Note,
			UpdatedAt:   nowStr,
		})
		return err
	})
	if err != nil {
		return domain.ResourceNote{}, err
	}
	return resourceNoteRowToDomain(saved), nil
}

// validateStoredResourceURL validates an arbitrary HTTP(S) resource link for persistence
// (accepts any host, preserves query/fragment/casing, normalizes scheme to lowercase,
// rejects credentials/whitespace/control chars/backslashes, and never echoes the raw URL).
func validateStoredResourceURL(raw *string) (string, error) {
	if raw == nil {
		return "", nil
	}
	val := *raw
	if val == "" || utf8.RuneCountInString(val) > domain.MaxResourceURLLen {
		return "", fmt.Errorf("%w: source_url must be 1–%d characters", domain.ErrValidation, domain.MaxResourceURLLen)
	}
	for _, r := range val {
		if unicode.IsSpace(r) || r < 32 || r == 127 {
			return "", fmt.Errorf("%w: source_url cannot contain whitespace or control characters", domain.ErrValidation)
		}
		if r == '\\' {
			return "", fmt.Errorf("%w: source_url cannot contain backslashes", domain.ErrValidation)
		}
	}

	scheme, rest, hasSep := strings.Cut(val, "://")
	if !hasSep {
		return "", fmt.Errorf("%w: source_url must start with http:// or https://", domain.ErrValidation)
	}
	lowerScheme := strings.ToLower(scheme)
	if lowerScheme != "http" && lowerScheme != "https" {
		return "", fmt.Errorf("%w: source_url must start with http:// or https://", domain.ErrValidation)
	}
	normalized := lowerScheme + "://" + rest

	parsed, err := url.Parse(normalized)
	if err != nil {
		return "", fmt.Errorf("%w: malformed source_url", domain.ErrValidation)
	}
	if parsed.Hostname() == "" {
		return "", fmt.Errorf("%w: source_url must include a host", domain.ErrValidation)
	}
	if parsed.User != nil {
		return "", fmt.Errorf("%w: source_url cannot contain credentials", domain.ErrValidation)
	}
	if portStr := parsed.Port(); portStr != "" {
		port, err := strconv.Atoi(portStr)
		if err != nil || port < 1 || port > 65535 {
			return "", fmt.Errorf("%w: source_url has invalid port", domain.ErrValidation)
		}
	}
	return normalized, nil
}

func emptyResourceNote() domain.ResourceNote {
	return domain.ResourceNote{
		Tags: domain.NewEmptyResourceTags(),
		Note: "",
	}
}

func resourceNoteRowToDomain(row sqlcgen.ResourceNote) domain.ResourceNote {
	note := domain.ResourceNote{
		Tags: domain.NewEmptyResourceTags(),
		Note: row.Note,
	}
	if row.SourceUrl != "" {
		u := row.SourceUrl
		note.SourceURL = &u
	}
	if row.SourceTitle != "" {
		t := row.SourceTitle
		note.SourceTitle = &t
	}
	if strings.TrimSpace(row.TagsJson) != "" && strings.TrimSpace(row.TagsJson) != "{}" {
		var parsed domain.ResourceTags
		if err := json.Unmarshal([]byte(row.TagsJson), &parsed); err == nil {
			parsed.EnsureSlicesNonNil()
			note.Tags = parsed
		}
	}
	if row.UpdatedAt != "" {
		if t, err := time.Parse(time.RFC3339Nano, row.UpdatedAt); err == nil {
			u := t.UTC()
			note.UpdatedAt = &u
		}
	}
	return note
}
