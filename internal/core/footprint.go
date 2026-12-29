package core

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"math"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

// FootprintFilter selects footprints for the /history timeline.
type FootprintFilter struct {
	Year   int
	Month  int
	WorkID string
}

// RecordFootprintInput describes a single flat footprint event to persist.
type RecordFootprintInput struct {
	WorkID       string
	Kind         domain.FootprintKind
	EpisodeID    *string
	EpisodeSort  *float64
	OccurredDate string // optional YYYY-MM-DD; defaults to occurredAt date
	OccurredAt   time.Time
	Source       domain.FootprintSource
}

// FootprintService manages flat watching footprints, same-day folding, and annual summaries.
type FootprintService struct {
	store *store.Store
	now   func() time.Time
}

// NewFootprintService constructs a FootprintService backed by st.
func NewFootprintService(st *store.Store, nowFn func() time.Time) *FootprintService {
	if nowFn == nil {
		nowFn = func() time.Time { return time.Now().UTC() }
	}
	return &FootprintService{
		store: st,
		now:   nowFn,
	}
}

// RecordTx inserts a footprint inside an existing write transaction.
func (s *FootprintService) RecordTx(ctx context.Context, q *sqlcgen.Queries, in RecordFootprintInput) (domain.Footprint, error) {
	if strings.TrimSpace(in.WorkID) == "" {
		return domain.Footprint{}, fmt.Errorf("%w: work_id is required", domain.ErrInvalidArgument)
	}
	if !in.Kind.Valid() {
		return domain.Footprint{}, fmt.Errorf("%w: invalid footprint kind %q", domain.ErrInvalidArgument, in.Kind)
	}
	if !in.Source.Valid() {
		return domain.Footprint{}, fmt.Errorf("%w: invalid footprint source %q", domain.ErrInvalidArgument, in.Source)
	}

	now := s.now().UTC()
	occurredAt := in.OccurredAt.UTC()
	if occurredAt.IsZero() {
		occurredAt = now
	}
	occurredDate := strings.TrimSpace(in.OccurredDate)
	if occurredDate == "" {
		occurredDate = occurredAt.Format("2006-01-02")
	} else if _, err := time.Parse("2006-01-02", occurredDate); err != nil {
		return domain.Footprint{}, fmt.Errorf("%w: occurred_date must be YYYY-MM-DD", domain.ErrInvalidArgument)
	}

	row, err := q.InsertFootprint(ctx, sqlcgen.InsertFootprintParams{
		ID:           domain.NewID(domain.PrefixFootpr),
		WorkID:       in.WorkID,
		Kind:         string(in.Kind),
		EpisodeID:    in.EpisodeID,
		EpisodeSort:  in.EpisodeSort,
		OccurredDate: occurredDate,
		OccurredAt:   occurredAt.Format(time.RFC3339Nano),
		Source:       string(in.Source),
		CreatedAt:    now.Format(time.RFC3339Nano),
	})
	if err != nil {
		return domain.Footprint{}, fmt.Errorf("insert footprint: %w", err)
	}
	return toDomainFootprint(row), nil
}

// ListTimeline returns footprints automatically folded by (occurred_date, work_id)
// along with annual summary statistics and available years.
func (s *FootprintService) ListTimeline(ctx context.Context, filter FootprintFilter) (domain.FootprintTimeline, error) {
	if filter.Month < 0 || filter.Month > 12 {
		return domain.FootprintTimeline{}, fmt.Errorf("%w: month must be between 1 and 12", domain.ErrInvalidArgument)
	}
	if filter.Month > 0 && filter.Year <= 0 {
		return domain.FootprintTimeline{}, fmt.Errorf("%w: year is required when month is specified", domain.ErrInvalidArgument)
	}

	var dateFrom, dateTo *string
	if filter.Year > 0 {
		if filter.Month > 0 {
			start := time.Date(filter.Year, time.Month(filter.Month), 1, 0, 0, 0, 0, time.UTC)
			end := start.AddDate(0, 1, -1)
			f := start.Format("2006-01-02")
			t := end.Format("2006-01-02")
			dateFrom = &f
			dateTo = &t
		} else {
			f := fmt.Sprintf("%04d-01-01", filter.Year)
			t := fmt.Sprintf("%04d-12-31", filter.Year)
			dateFrom = &f
			dateTo = &t
		}
	}

	var workID *string
	if trimmed := strings.TrimSpace(filter.WorkID); trimmed != "" {
		workID = &trimmed
	}

	rows, err := s.store.Reader().ListFootprintsWithWork(ctx, sqlcgen.ListFootprintsWithWorkParams{
		DateFrom: dateFrom,
		DateTo:   dateTo,
		WorkID:   workID,
	})
	if err != nil {
		return domain.FootprintTimeline{}, fmt.Errorf("list footprints: %w", err)
	}

	yearsRaw, err := s.store.Reader().ListFootprintYears(ctx)
	if err != nil {
		return domain.FootprintTimeline{}, fmt.Errorf("list footprint years: %w", err)
	}
	availableYears := make([]int, 0, len(yearsRaw))
	for _, y := range yearsRaw {
		if y > 0 {
			availableYears = append(availableYears, int(y))
		}
	}

	summaryYear := filter.Year
	if summaryYear <= 0 {
		if len(availableYears) > 0 {
			summaryYear = availableYears[0]
		} else {
			summaryYear = s.now().UTC().Year()
		}
	}
	summaryRow, err := s.store.Reader().GetFootprintYearSummary(ctx, sqlcgen.GetFootprintYearSummaryParams{
		DateFrom: fmt.Sprintf("%04d-01-01", summaryYear),
		DateTo:   fmt.Sprintf("%04d-12-31", summaryYear),
	})
	if err != nil {
		return domain.FootprintTimeline{}, fmt.Errorf("get footprint year summary: %w", err)
	}

	groups := foldFootprintRows(rows)
	return domain.FootprintTimeline{
		Groups: groups,
		Summary: &domain.FootprintYearSummary{
			Year:            summaryYear,
			WorksCompleted:  summaryRow.WorksCompleted,
			EpisodesWatched: summaryRow.EpisodesWatched,
			ActiveDays:      summaryRow.ActiveDays,
		},
		AvailableYears: availableYears,
	}, nil
}

// CreateManualCompletion manually records a work_completed footprint for a specific date.
func (s *FootprintService) CreateManualCompletion(ctx context.Context, principal domain.Principal, workID, occurredDate string) (domain.Footprint, error) {
	if !principal.CanWrite() {
		return domain.Footprint{}, domain.ErrForbidden
	}
	workID = strings.TrimSpace(workID)
	if workID == "" {
		return domain.Footprint{}, fmt.Errorf("%w: work_id is required", domain.ErrInvalidArgument)
	}
	parsedDate, err := time.Parse("2006-01-02", strings.TrimSpace(occurredDate))
	if err != nil {
		return domain.Footprint{}, fmt.Errorf("%w: occurred_date must be YYYY-MM-DD", domain.ErrInvalidArgument)
	}

	// Verify work exists.
	if _, err := s.store.Reader().GetWorkByID(ctx, workID); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.Footprint{}, domain.ErrNotFound
		}
		return domain.Footprint{}, fmt.Errorf("get work: %w", err)
	}

	var created domain.Footprint
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		fp, err := s.RecordTx(ctx, q, RecordFootprintInput{
			WorkID:       workID,
			Kind:         domain.FootprintWorkCompleted,
			OccurredDate: parsedDate.Format("2006-01-02"),
			OccurredAt:   time.Date(parsedDate.Year(), parsedDate.Month(), parsedDate.Day(), 12, 0, 0, 0, time.UTC),
			Source:       domain.FootprintSourceManual,
		})
		if err != nil {
			return err
		}
		created = fp
		return nil
	})
	if err != nil {
		return domain.Footprint{}, err
	}
	return created, nil
}

// UpdateDate changes the occurred_date of an existing footprint.
func (s *FootprintService) UpdateDate(ctx context.Context, principal domain.Principal, footprintID, occurredDate string) (domain.Footprint, error) {
	if !principal.CanWrite() {
		return domain.Footprint{}, domain.ErrForbidden
	}
	parsedDate, err := time.Parse("2006-01-02", strings.TrimSpace(occurredDate))
	if err != nil {
		return domain.Footprint{}, fmt.Errorf("%w: occurred_date must be YYYY-MM-DD", domain.ErrInvalidArgument)
	}

	existing, err := s.store.Reader().GetFootprintByID(ctx, footprintID)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.Footprint{}, domain.ErrNotFound
		}
		return domain.Footprint{}, fmt.Errorf("get footprint: %w", err)
	}

	// Preserve time-of-day if parseable, otherwise noon UTC.
	hour, minute, sec, nsec := 12, 0, 0, 0
	if oldAt, err := time.Parse(time.RFC3339Nano, existing.OccurredAt); err == nil {
		hour, minute, sec, nsec = oldAt.Hour(), oldAt.Minute(), oldAt.Second(), oldAt.Nanosecond()
	}
	newAt := time.Date(parsedDate.Year(), parsedDate.Month(), parsedDate.Day(), hour, minute, sec, nsec, time.UTC)

	updated, err := s.store.Writer().UpdateFootprintDate(ctx, sqlcgen.UpdateFootprintDateParams{
		OccurredDate: parsedDate.Format("2006-01-02"),
		OccurredAt:   newAt.Format(time.RFC3339Nano),
		ID:           footprintID,
	})
	if err != nil {
		return domain.Footprint{}, fmt.Errorf("update footprint date: %w", err)
	}
	return toDomainFootprint(updated), nil
}

// Delete removes a single footprint record.
func (s *FootprintService) Delete(ctx context.Context, principal domain.Principal, footprintID string) error {
	if !principal.CanWrite() {
		return domain.ErrForbidden
	}
	affected, err := s.store.Writer().DeleteFootprint(ctx, footprintID)
	if err != nil {
		return fmt.Errorf("delete footprint: %w", err)
	}
	if affected == 0 {
		return domain.ErrNotFound
	}
	return nil
}

type groupKey struct {
	date   string
	workID string
}

func foldFootprintRows(rows []sqlcgen.ListFootprintsWithWorkRow) []domain.FootprintGroup {
	if len(rows) == 0 {
		return []domain.FootprintGroup{}
	}

	groups := make([]domain.FootprintGroup, 0)
	indexByKey := make(map[groupKey]int)

	for _, r := range rows {
		fp := domain.Footprint{
			ID:           r.ID,
			WorkID:       r.WorkID,
			Kind:         domain.FootprintKind(r.Kind),
			EpisodeID:    r.EpisodeID,
			EpisodeSort:  r.EpisodeSort,
			OccurredDate: r.OccurredDate,
			OccurredAt:   parseTimeOrZero(r.OccurredAt),
			Source:       domain.FootprintSource(r.Source),
			CreatedAt:    parseTimeOrZero(r.CreatedAt),
		}

		key := groupKey{date: r.OccurredDate, workID: r.WorkID}
		idx, ok := indexByKey[key]
		if !ok {
			idx = len(groups)
			indexByKey[key] = idx
			groups = append(groups, domain.FootprintGroup{
				OccurredDate:   r.OccurredDate,
				WorkID:         r.WorkID,
				WorkName:       r.WorkName,
				WorkNameCN:     r.WorkNameCn,
				WorkImageURL:   r.WorkImageUrl,
				LatestOccurred: fp.OccurredAt,
				Items:          []domain.Footprint{},
			})
		}

		g := &groups[idx]
		if fp.OccurredAt.After(g.LatestOccurred) {
			g.LatestOccurred = fp.OccurredAt
		}
		if fp.Kind == domain.FootprintWorkCompleted {
			g.WorkCompleted = true
		}
		g.Items = append(g.Items, fp)
	}

	for i := range groups {
		finalizeFootprintGroup(&groups[i])
	}
	return groups
}

func finalizeFootprintGroup(g *domain.FootprintGroup) {
	var epSorts []float64
	epCount := 0
	for _, item := range g.Items {
		if item.Kind == domain.FootprintEpisodeWatched {
			epCount++
			if item.EpisodeSort != nil {
				epSorts = append(epSorts, *item.EpisodeSort)
			}
		}
	}
	g.EpisodeCount = epCount
	g.EpisodeLabel = formatEpisodeRangeLabel(epSorts)

	switch {
	case g.EpisodeLabel != "" && g.WorkCompleted:
		g.Summary = g.EpisodeLabel + " · 已看完"
	case g.EpisodeLabel != "":
		g.Summary = g.EpisodeLabel
	case g.WorkCompleted:
		g.Summary = "已看完"
	case epCount > 0:
		g.Summary = fmt.Sprintf("观看 %d 集", epCount)
	}
}

// formatEpisodeRangeLabel formats sorted episode numbers into compact ranges (e.g. "EP 1–12", "EP 1–3, 5").
func formatEpisodeRangeLabel(sorts []float64) string {
	if len(sorts) == 0 {
		return ""
	}
	sorted := append([]float64(nil), sorts...)
	sort.Float64s(sorted)

	// Deduplicate.
	unique := sorted[:0]
	for _, v := range sorted {
		if len(unique) == 0 || unique[len(unique)-1] != v {
			unique = append(unique, v)
		}
	}

	var parts []string
	start := unique[0]
	prev := unique[0]

	flush := func(a, b float64) {
		if a == b {
			parts = append(parts, formatEpNumber(a))
		} else {
			parts = append(parts, formatEpNumber(a)+"–"+formatEpNumber(b))
		}
	}

	for i := 1; i < len(unique); i++ {
		cur := unique[i]
		if isInteger(prev) && isInteger(cur) && cur == prev+1 {
			prev = cur
			continue
		}
		flush(start, prev)
		start = cur
		prev = cur
	}
	flush(start, prev)
	return "EP " + strings.Join(parts, ", ")
}

func isInteger(v float64) bool {
	return math.Trunc(v) == v
}

func formatEpNumber(v float64) string {
	return strconv.FormatFloat(v, 'f', -1, 64)
}

func toDomainFootprint(r sqlcgen.Footprint) domain.Footprint {
	return domain.Footprint{
		ID:           r.ID,
		WorkID:       r.WorkID,
		Kind:         domain.FootprintKind(r.Kind),
		EpisodeID:    r.EpisodeID,
		EpisodeSort:  r.EpisodeSort,
		OccurredDate: r.OccurredDate,
		OccurredAt:   parseTimeOrZero(r.OccurredAt),
		Source:       domain.FootprintSource(r.Source),
		CreatedAt:    parseTimeOrZero(r.CreatedAt),
	}
}

func parseTimeOrZero(s string) time.Time {
	if t, err := time.Parse(time.RFC3339Nano, s); err == nil {
		return t.UTC()
	}
	if t, err := time.Parse(time.RFC3339, s); err == nil {
		return t.UTC()
	}
	return time.Time{}
}
