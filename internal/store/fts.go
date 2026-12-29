package store

import (
	"context"
	"fmt"

	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

// ListWorksFTSParams configures a single-SQL FTS5 trigram query on works.
type ListWorksFTSParams struct {
	FTSQuery    string
	Status      *string
	MediaStatus *string
	Limit       int64
	Offset      int64
}

// ListWorksFTS executes a single SQL query joining works with works_fts (trigram FTS5).
func (s *Store) ListWorksFTS(ctx context.Context, arg ListWorksFTSParams) ([]sqlcgen.ListWorksRow, error) {
	const query = `
SELECT
    w.id,
    w.bangumi_subject_id,
    w.name,
    w.name_cn,
    w.image_url,
    w.summary,
    w.air_date,
    w.total_episodes,
    w.score,
    w.rank,
    w.status,
    w.collected_at,
    w.bangumi_updated_at,
    w.tmdb_override,
    w.tmdb_resolved,
    w.media_status,
    w.created_at,
    w.updated_at,
    CAST((SELECT COUNT(*) FROM episodes e WHERE e.work_id = w.id AND e.ep_type = 0 AND e.status = 'completed') AS INTEGER) AS watched_episodes
FROM works w
WHERE w.status IS NOT NULL
  AND w.rowid IN (SELECT rowid FROM works_fts WHERE works_fts MATCH ?)
  AND (? IS NULL OR w.status = ?)
  AND (? IS NULL OR w.media_status = ?)
ORDER BY w.updated_at DESC, w.id DESC
LIMIT ? OFFSET ?`

	rows, err := s.readDB.QueryContext(ctx, query,
		arg.FTSQuery,
		arg.Status, arg.Status,
		arg.MediaStatus, arg.MediaStatus,
		arg.Limit, arg.Offset,
	)
	if err != nil {
		return nil, fmt.Errorf("list works fts: %w", err)
	}
	defer func() { _ = rows.Close() }()

	items := []sqlcgen.ListWorksRow{}
	for rows.Next() {
		var i sqlcgen.ListWorksRow
		if err := rows.Scan(
			&i.ID,
			&i.BangumiSubjectID,
			&i.Name,
			&i.NameCn,
			&i.ImageUrl,
			&i.Summary,
			&i.AirDate,
			&i.TotalEpisodes,
			&i.Score,
			&i.Rank,
			&i.Status,
			&i.CollectedAt,
			&i.BangumiUpdatedAt,
			&i.TmdbOverride,
			&i.TmdbResolved,
			&i.MediaStatus,
			&i.CreatedAt,
			&i.UpdatedAt,
			&i.WatchedEpisodes,
		); err != nil {
			return nil, fmt.Errorf("scan works fts row: %w", err)
		}
		items = append(items, i)
	}
	if err := rows.Err(); err != nil {
		return nil, fmt.Errorf("iterate works fts rows: %w", err)
	}
	return items, nil
}

// CountWorksFTS counts matching works for an FTS5 trigram query.
func (s *Store) CountWorksFTS(ctx context.Context, ftsQuery string, status, mediaStatus *string) (int64, error) {
	const query = `
SELECT COUNT(*) FROM works w
WHERE w.status IS NOT NULL
  AND w.rowid IN (SELECT rowid FROM works_fts WHERE works_fts MATCH ?)
  AND (? IS NULL OR w.status = ?)
  AND (? IS NULL OR w.media_status = ?)`

	var count int64
	if err := s.readDB.QueryRowContext(ctx, query,
		ftsQuery,
		status, status,
		mediaStatus, mediaStatus,
	).Scan(&count); err != nil {
		return 0, fmt.Errorf("count works fts: %w", err)
	}
	return count, nil
}

// RebuildWorksFTS rebuilds the works_fts trigram FTS5 index from the works table.
func (s *Store) RebuildWorksFTS(ctx context.Context) error {
	tx, err := s.writeDB.BeginTx(ctx, nil)
	if err != nil {
		return fmt.Errorf("begin fts rebuild tx: %w", err)
	}
	if _, err := tx.ExecContext(ctx, `INSERT INTO works_fts(works_fts) VALUES ('rebuild')`); err != nil {
		_ = tx.Rollback()
		return fmt.Errorf("rebuild works_fts: %w", err)
	}
	if err := tx.Commit(); err != nil {
		return fmt.Errorf("commit fts rebuild tx: %w", err)
	}
	return nil
}
