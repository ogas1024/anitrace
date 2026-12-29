package core

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

// BackupOptions configures optional metadata/clock overrides for BackupService.
type BackupOptions struct {
	AppVersion string
	Now        func() time.Time
}

// BackupService handles versioned full JSON export and empty-database restore.
// Credentials, password hashes, sessions, API tokens, and app_settings are strictly excluded.
type BackupService struct {
	store      *store.Store
	appVersion string
	now        func() time.Time
}

// NewBackupService constructs a BackupService backed by st.
func NewBackupService(st *store.Store, opts BackupOptions) *BackupService {
	nowFn := opts.Now
	if nowFn == nil {
		nowFn = func() time.Time { return time.Now().UTC() }
	}
	return &BackupService{
		store:      st,
		appVersion: strings.TrimSpace(opts.AppVersion),
		now:        nowFn,
	}
}

// Export builds a portable, versioned JSON backup of all user domain data
// (works, episodes, resource_notes, media_bindings, footprints).
// Sessions, API tokens, admin password hashes, and encrypted third-party credentials
// are never queried or emitted.
func (s *BackupService) Export(ctx context.Context) (domain.BackupDocument, error) {
	q := s.store.Reader()

	workRows, err := q.ListAllWorksForBackup(ctx)
	if err != nil {
		return domain.BackupDocument{}, fmt.Errorf("export works: %w", err)
	}
	epRows, err := q.ListAllEpisodesForBackup(ctx)
	if err != nil {
		return domain.BackupDocument{}, fmt.Errorf("export episodes: %w", err)
	}
	rnRows, err := q.ListAllResourceNotesForBackup(ctx)
	if err != nil {
		return domain.BackupDocument{}, fmt.Errorf("export resource notes: %w", err)
	}
	mbRows, err := q.ListAllMediaBindingsForBackup(ctx)
	if err != nil {
		return domain.BackupDocument{}, fmt.Errorf("export media bindings: %w", err)
	}
	fpRows, err := q.ListAllFootprintsForBackup(ctx)
	if err != nil {
		return domain.BackupDocument{}, fmt.Errorf("export footprints: %w", err)
	}

	doc := domain.BackupDocument{
		FormatVersion: domain.BackupFormatVersion,
		AppVersion:    s.appVersion,
		ExportedAt:    s.now().UTC(),
		Works:         make([]domain.BackupWork, 0, len(workRows)),
		Episodes:      make([]domain.BackupEpisode, 0, len(epRows)),
		ResourceNotes: make([]domain.BackupResourceNote, 0, len(rnRows)),
		MediaBindings: make([]domain.BackupMediaBinding, 0, len(mbRows)),
		Footprints:    make([]domain.BackupFootprint, 0, len(fpRows)),
	}

	for _, r := range workRows {
		w := domain.BackupWork{
			ID:               r.ID,
			BangumiSubjectID: r.BangumiSubjectID,
			Name:             r.Name,
			NameCN:           r.NameCn,
			ImageURL:         r.ImageUrl,
			Summary:          r.Summary,
			AirDate:          r.AirDate,
			TotalEpisodes:    r.TotalEpisodes,
			Score:            r.Score,
			Rank:             r.Rank,
			TMDBOverride:     r.TmdbOverride,
			TMDBResolved:     r.TmdbResolved,
			MediaStatus:      domain.MediaStatus(r.MediaStatus),
			CreatedAt:        parseTimeOrZero(r.CreatedAt),
			UpdatedAt:        parseTimeOrZero(r.UpdatedAt),
		}
		if r.Status != nil {
			st := domain.CollectionStatus(*r.Status)
			w.Status = &st
		}
		if r.CollectedAt != nil {
			if t := parseTimeOrZero(*r.CollectedAt); !t.IsZero() {
				w.CollectedAt = &t
			}
		}
		if r.BangumiUpdatedAt != nil {
			if t := parseTimeOrZero(*r.BangumiUpdatedAt); !t.IsZero() {
				w.BangumiUpdatedAt = &t
			}
		}
		doc.Works = append(doc.Works, w)
	}

	for _, r := range epRows {
		doc.Episodes = append(doc.Episodes, domain.BackupEpisode{
			ID:               r.ID,
			WorkID:           r.WorkID,
			BangumiEpisodeID: r.BangumiEpisodeID,
			EpType:           r.EpType,
			Sort:             r.Sort,
			Name:             r.Name,
			NameCN:           r.NameCn,
			AirDate:          r.AirDate,
			Status:           domain.EpisodeStatus(r.Status),
			UpdatedAt:        parseTimeOrZero(r.UpdatedAt),
		})
	}

	for _, r := range rnRows {
		dn := resourceNoteRowToDomain(r)
		updatedAt := s.now().UTC()
		if dn.UpdatedAt != nil {
			updatedAt = dn.UpdatedAt.UTC()
		}
		doc.ResourceNotes = append(doc.ResourceNotes, domain.BackupResourceNote{
			WorkID:      r.WorkID,
			SourceURL:   dn.SourceURL,
			SourceTitle: dn.SourceTitle,
			Tags:        dn.Tags,
			Note:        dn.Note,
			UpdatedAt:   updatedAt,
		})
	}

	for _, r := range mbRows {
		doc.MediaBindings = append(doc.MediaBindings, domain.BackupMediaBinding{
			ID:           r.ID,
			WorkID:       r.WorkID,
			ServerID:     r.ServerID,
			EmbyItemID:   r.EmbyItemID,
			Kind:         domain.MediaBindingKind(r.Kind),
			TMDBID:       r.TmdbID,
			SeasonNumber: r.SeasonNumber,
			EpisodeStart: r.EpisodeStart,
			EpisodeEnd:   r.EpisodeEnd,
			Source:       domain.MediaBindingSource(r.Source),
			ConfirmedAt:  parseTimeOrZero(r.ConfirmedAt),
		})
	}

	for _, r := range fpRows {
		doc.Footprints = append(doc.Footprints, domain.BackupFootprint{
			ID:           r.ID,
			WorkID:       r.WorkID,
			Kind:         domain.FootprintKind(r.Kind),
			EpisodeID:    r.EpisodeID,
			EpisodeSort:  r.EpisodeSort,
			OccurredDate: r.OccurredDate,
			OccurredAt:   parseTimeOrZero(r.OccurredAt),
			Source:       domain.FootprintSource(r.Source),
			CreatedAt:    parseTimeOrZero(r.CreatedAt),
		})
	}

	return doc, nil
}

// Restore imports a validated BackupDocument into an empty database.
// Only interactive admin sessions may perform restore; any Bearer API token is rejected.
func (s *BackupService) Restore(ctx context.Context, principal domain.Principal, doc domain.BackupDocument) (domain.BackupRestoreSummary, error) {
	if !principal.IsSession() {
		return domain.BackupRestoreSummary{}, fmt.Errorf("%w: full restore requires an admin session", domain.ErrForbidden)
	}

	normalizedNotes, err := validateBackupDocument(&doc)
	if err != nil {
		return domain.BackupRestoreSummary{}, err
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		counts, err := q.CountBackupDomainRows(ctx)
		if err != nil {
			return fmt.Errorf("check empty database: %w", err)
		}
		if counts.WorksCount > 0 || counts.EpisodesCount > 0 || counts.ResourceNotesCount > 0 || counts.MediaBindingsCount > 0 || counts.FootprintsCount > 0 {
			return fmt.Errorf("%w: target database is not empty; restore requires an empty database", domain.ErrConflict)
		}

		for _, w := range doc.Works {
			var statusPtr *string
			if w.Status != nil {
				st := string(*w.Status)
				statusPtr = &st
			}
			var collectedAt *string
			if w.CollectedAt != nil && !w.CollectedAt.IsZero() {
				v := w.CollectedAt.UTC().Format(time.RFC3339Nano)
				collectedAt = &v
			}
			var bgmUpdatedAt *string
			if w.BangumiUpdatedAt != nil && !w.BangumiUpdatedAt.IsZero() {
				v := w.BangumiUpdatedAt.UTC().Format(time.RFC3339Nano)
				bgmUpdatedAt = &v
			}
			mediaStatus := w.MediaStatus
			if mediaStatus == "" {
				mediaStatus = domain.MediaUnknown
			}
			createdAt := formatTimeOrFallback(w.CreatedAt, nowStr)
			updatedAt := formatTimeOrFallback(w.UpdatedAt, createdAt)

			if err := q.InsertWorkForRestore(ctx, sqlcgen.InsertWorkForRestoreParams{
				ID:               w.ID,
				BangumiSubjectID: w.BangumiSubjectID,
				Name:             w.Name,
				NameCn:           w.NameCN,
				ImageUrl:         w.ImageURL,
				Summary:          w.Summary,
				AirDate:          w.AirDate,
				TotalEpisodes:    w.TotalEpisodes,
				Score:            w.Score,
				Rank:             w.Rank,
				Status:           statusPtr,
				CollectedAt:      collectedAt,
				BangumiUpdatedAt: bgmUpdatedAt,
				TmdbOverride:     w.TMDBOverride,
				TmdbResolved:     w.TMDBResolved,
				MediaStatus:      string(mediaStatus),
				CreatedAt:        createdAt,
				UpdatedAt:        updatedAt,
			}); err != nil {
				return fmt.Errorf("restore work %s: %w", w.ID, err)
			}
		}

		for _, ep := range doc.Episodes {
			if err := q.InsertEpisodeForRestore(ctx, sqlcgen.InsertEpisodeForRestoreParams{
				ID:               ep.ID,
				WorkID:           ep.WorkID,
				BangumiEpisodeID: ep.BangumiEpisodeID,
				EpType:           ep.EpType,
				Sort:             ep.Sort,
				Name:             ep.Name,
				NameCn:           ep.NameCN,
				AirDate:          ep.AirDate,
				Status:           string(ep.Status),
				UpdatedAt:        formatTimeOrFallback(ep.UpdatedAt, nowStr),
			}); err != nil {
				return fmt.Errorf("restore episode %s: %w", ep.ID, err)
			}
		}

		for _, rn := range normalizedNotes {
			if err := q.InsertResourceNoteForRestore(ctx, sqlcgen.InsertResourceNoteForRestoreParams{
				WorkID:      rn.workID,
				SourceUrl:   rn.sourceURL,
				SourceTitle: rn.sourceTitle,
				TagsJson:    rn.tagsJSON,
				Note:        rn.note,
				UpdatedAt:   formatTimeOrFallback(rn.updatedAt, nowStr),
			}); err != nil {
				return fmt.Errorf("restore resource note %s: %w", rn.workID, err)
			}
		}

		for _, mb := range doc.MediaBindings {
			if err := q.InsertMediaBindingForRestore(ctx, sqlcgen.InsertMediaBindingForRestoreParams{
				ID:           mb.ID,
				WorkID:       mb.WorkID,
				ServerID:     mb.ServerID,
				EmbyItemID:   mb.EmbyItemID,
				Kind:         string(mb.Kind),
				TmdbID:       mb.TMDBID,
				SeasonNumber: mb.SeasonNumber,
				EpisodeStart: mb.EpisodeStart,
				EpisodeEnd:   mb.EpisodeEnd,
				Source:       string(mb.Source),
				ConfirmedAt:  formatTimeOrFallback(mb.ConfirmedAt, nowStr),
			}); err != nil {
				return fmt.Errorf("restore media binding %s: %w", mb.ID, err)
			}
		}

		for _, fp := range doc.Footprints {
			occurredAt := formatTimeOrFallback(fp.OccurredAt, fp.OccurredDate+"T12:00:00Z")
			createdAt := formatTimeOrFallback(fp.CreatedAt, occurredAt)
			if err := q.InsertFootprintForRestore(ctx, sqlcgen.InsertFootprintForRestoreParams{
				ID:           fp.ID,
				WorkID:       fp.WorkID,
				Kind:         string(fp.Kind),
				EpisodeID:    fp.EpisodeID,
				EpisodeSort:  fp.EpisodeSort,
				OccurredDate: fp.OccurredDate,
				OccurredAt:   occurredAt,
				Source:       string(fp.Source),
				CreatedAt:    createdAt,
			}); err != nil {
				return fmt.Errorf("restore footprint %s: %w", fp.ID, err)
			}
		}

		return nil
	})
	if err != nil {
		return domain.BackupRestoreSummary{}, err
	}

	return domain.BackupRestoreSummary{
		FormatVersion:         doc.FormatVersion,
		WorksRestored:         len(doc.Works),
		EpisodesRestored:      len(doc.Episodes),
		ResourceNotesRestored: len(doc.ResourceNotes),
		MediaBindingsRestored: len(doc.MediaBindings),
		FootprintsRestored:    len(doc.Footprints),
	}, nil
}

type normalizedBackupResourceNote struct {
	workID      string
	sourceURL   string
	sourceTitle string
	tagsJSON    string
	note        string
	updatedAt   time.Time
}

func validateBackupDocument(doc *domain.BackupDocument) ([]normalizedBackupResourceNote, error) {
	if doc.FormatVersion != domain.BackupFormatVersion {
		return nil, fmt.Errorf("%w: unsupported backup format_version %d (expected %d)", domain.ErrValidation, doc.FormatVersion, domain.BackupFormatVersion)
	}

	workIDs := make(map[string]struct{}, len(doc.Works))
	subjectIDs := make(map[int64]struct{}, len(doc.Works))
	for i := range doc.Works {
		w := &doc.Works[i]
		w.ID = strings.TrimSpace(w.ID)
		if w.ID == "" {
			return nil, fmt.Errorf("%w: works[%d].id is required", domain.ErrValidation, i)
		}
		if _, dup := workIDs[w.ID]; dup {
			return nil, fmt.Errorf("%w: duplicate work id %q", domain.ErrValidation, w.ID)
		}
		if w.BangumiSubjectID <= 0 {
			return nil, fmt.Errorf("%w: works[%d].bangumi_subject_id must be positive", domain.ErrValidation, i)
		}
		if _, dup := subjectIDs[w.BangumiSubjectID]; dup {
			return nil, fmt.Errorf("%w: duplicate bangumi_subject_id %d", domain.ErrValidation, w.BangumiSubjectID)
		}
		if strings.TrimSpace(w.Name) == "" {
			return nil, fmt.Errorf("%w: works[%d].name is required", domain.ErrValidation, i)
		}
		if w.Status != nil && !w.Status.Valid() {
			return nil, fmt.Errorf("%w: works[%d].status %q is invalid", domain.ErrValidation, i, *w.Status)
		}
		if w.MediaStatus != "" && !w.MediaStatus.Valid() {
			return nil, fmt.Errorf("%w: works[%d].media_status %q is invalid", domain.ErrValidation, i, w.MediaStatus)
		}
		workIDs[w.ID] = struct{}{}
		subjectIDs[w.BangumiSubjectID] = struct{}{}
	}

	epIDs := make(map[string]struct{}, len(doc.Episodes))
	bgmEpIDs := make(map[int64]struct{}, len(doc.Episodes))
	for i := range doc.Episodes {
		ep := &doc.Episodes[i]
		ep.ID = strings.TrimSpace(ep.ID)
		if ep.ID == "" {
			return nil, fmt.Errorf("%w: episodes[%d].id is required", domain.ErrValidation, i)
		}
		if _, dup := epIDs[ep.ID]; dup {
			return nil, fmt.Errorf("%w: duplicate episode id %q", domain.ErrValidation, ep.ID)
		}
		if _, ok := workIDs[ep.WorkID]; !ok {
			return nil, fmt.Errorf("%w: episodes[%d].work_id %q does not match any work", domain.ErrValidation, i, ep.WorkID)
		}
		if ep.BangumiEpisodeID <= 0 {
			return nil, fmt.Errorf("%w: episodes[%d].bangumi_episode_id must be positive", domain.ErrValidation, i)
		}
		if _, dup := bgmEpIDs[ep.BangumiEpisodeID]; dup {
			return nil, fmt.Errorf("%w: duplicate bangumi_episode_id %d", domain.ErrValidation, ep.BangumiEpisodeID)
		}
		if !ep.Status.Valid() {
			return nil, fmt.Errorf("%w: episodes[%d].status %q is invalid", domain.ErrValidation, i, ep.Status)
		}
		epIDs[ep.ID] = struct{}{}
		bgmEpIDs[ep.BangumiEpisodeID] = struct{}{}
	}

	noteWorkIDs := make(map[string]struct{}, len(doc.ResourceNotes))
	normalizedNotes := make([]normalizedBackupResourceNote, 0, len(doc.ResourceNotes))
	for i := range doc.ResourceNotes {
		rn := &doc.ResourceNotes[i]
		if _, ok := workIDs[rn.WorkID]; !ok {
			return nil, fmt.Errorf("%w: resource_notes[%d].work_id %q does not match any work", domain.ErrValidation, i, rn.WorkID)
		}
		if _, dup := noteWorkIDs[rn.WorkID]; dup {
			return nil, fmt.Errorf("%w: duplicate resource_note for work_id %q", domain.ErrValidation, rn.WorkID)
		}
		normalizedURL, err := validateStoredResourceURL(rn.SourceURL)
		if err != nil {
			return nil, fmt.Errorf("resource_notes[%d]: %w", i, err)
		}
		var sourceTitle string
		if rn.SourceTitle != nil {
			if strings.TrimSpace(*rn.SourceTitle) == "" {
				return nil, fmt.Errorf("%w: resource_notes[%d].source_title cannot be blank", domain.ErrValidation, i)
			}
			if utf8.RuneCountInString(*rn.SourceTitle) > domain.MaxResourceTitleLen {
				return nil, fmt.Errorf("%w: resource_notes[%d].source_title exceeds %d characters", domain.ErrValidation, i, domain.MaxResourceTitleLen)
			}
			sourceTitle = *rn.SourceTitle
		}
		if utf8.RuneCountInString(rn.Note) > domain.MaxResourceNoteLen {
			return nil, fmt.Errorf("%w: resource_notes[%d].note exceeds %d characters", domain.ErrValidation, i, domain.MaxResourceNoteLen)
		}
		tags := rn.Tags
		if err := tags.Validate(); err != nil {
			return nil, fmt.Errorf("resource_notes[%d]: %w", i, err)
		}
		tagsJSON, err := json.Marshal(tags)
		if err != nil {
			return nil, fmt.Errorf("marshal resource_notes[%d] tags: %w", i, err)
		}
		noteWorkIDs[rn.WorkID] = struct{}{}
		normalizedNotes = append(normalizedNotes, normalizedBackupResourceNote{
			workID:      rn.WorkID,
			sourceURL:   normalizedURL,
			sourceTitle: sourceTitle,
			tagsJSON:    string(tagsJSON),
			note:        rn.Note,
			updatedAt:   rn.UpdatedAt,
		})
	}

	bindingIDs := make(map[string]struct{}, len(doc.MediaBindings))
	for i := range doc.MediaBindings {
		mb := &doc.MediaBindings[i]
		mb.ID = strings.TrimSpace(mb.ID)
		if mb.ID == "" {
			return nil, fmt.Errorf("%w: media_bindings[%d].id is required", domain.ErrValidation, i)
		}
		if _, dup := bindingIDs[mb.ID]; dup {
			return nil, fmt.Errorf("%w: duplicate media_binding id %q", domain.ErrValidation, mb.ID)
		}
		if _, ok := workIDs[mb.WorkID]; !ok {
			return nil, fmt.Errorf("%w: media_bindings[%d].work_id %q does not match any work", domain.ErrValidation, i, mb.WorkID)
		}
		if strings.TrimSpace(mb.ServerID) == "" || strings.TrimSpace(mb.EmbyItemID) == "" {
			return nil, fmt.Errorf("%w: media_bindings[%d] requires server_id and emby_item_id", domain.ErrValidation, i)
		}
		if !mb.Kind.Valid() {
			return nil, fmt.Errorf("%w: media_bindings[%d].kind %q is invalid", domain.ErrValidation, i, mb.Kind)
		}
		if !mb.Source.Valid() {
			return nil, fmt.Errorf("%w: media_bindings[%d].source %q is invalid", domain.ErrValidation, i, mb.Source)
		}
		if mb.Kind == domain.MediaBindingMovie {
			if mb.SeasonNumber != nil || mb.EpisodeStart != nil || mb.EpisodeEnd != nil {
				return nil, fmt.Errorf("%w: media_bindings[%d] movie binding cannot set season_number or episode range", domain.ErrValidation, i)
			}
		}
		if (mb.EpisodeStart != nil) != (mb.EpisodeEnd != nil) {
			return nil, fmt.Errorf("%w: media_bindings[%d] episode_start and episode_end must be provided together", domain.ErrValidation, i)
		}
		if mb.EpisodeStart != nil && mb.EpisodeEnd != nil {
			if *mb.EpisodeStart < 1 || *mb.EpisodeEnd < *mb.EpisodeStart {
				return nil, fmt.Errorf("%w: media_bindings[%d] has invalid episode range", domain.ErrValidation, i)
			}
		}
		bindingIDs[mb.ID] = struct{}{}
	}

	fpIDs := make(map[string]struct{}, len(doc.Footprints))
	for i := range doc.Footprints {
		fp := &doc.Footprints[i]
		fp.ID = strings.TrimSpace(fp.ID)
		if fp.ID == "" {
			return nil, fmt.Errorf("%w: footprints[%d].id is required", domain.ErrValidation, i)
		}
		if _, dup := fpIDs[fp.ID]; dup {
			return nil, fmt.Errorf("%w: duplicate footprint id %q", domain.ErrValidation, fp.ID)
		}
		if _, ok := workIDs[fp.WorkID]; !ok {
			return nil, fmt.Errorf("%w: footprints[%d].work_id %q does not match any work", domain.ErrValidation, i, fp.WorkID)
		}
		if !fp.Kind.Valid() {
			return nil, fmt.Errorf("%w: footprints[%d].kind %q is invalid", domain.ErrValidation, i, fp.Kind)
		}
		if !fp.Source.Valid() {
			return nil, fmt.Errorf("%w: footprints[%d].source %q is invalid", domain.ErrValidation, i, fp.Source)
		}
		if _, err := time.Parse("2006-01-02", strings.TrimSpace(fp.OccurredDate)); err != nil {
			return nil, fmt.Errorf("%w: footprints[%d].occurred_date must be YYYY-MM-DD", domain.ErrValidation, i)
		}
		fpIDs[fp.ID] = struct{}{}
	}

	return normalizedNotes, nil
}

func formatTimeOrFallback(t time.Time, fallback string) string {
	if !t.IsZero() {
		return t.UTC().Format(time.RFC3339Nano)
	}
	return fallback
}
