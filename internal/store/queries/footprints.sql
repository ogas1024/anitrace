-- name: InsertFootprint :one
INSERT INTO footprints (
    id, work_id, kind, episode_id, episode_sort, occurred_date, occurred_at, source, created_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?, ?, ?
)
RETURNING *;

-- name: GetFootprintByID :one
SELECT * FROM footprints WHERE id = ? LIMIT 1;

-- name: ListFootprintsWithWork :many
SELECT
    f.id,
    f.work_id,
    f.kind,
    f.episode_id,
    f.episode_sort,
    f.occurred_date,
    f.occurred_at,
    f.source,
    f.created_at,
    w.name AS work_name,
    w.name_cn AS work_name_cn,
    w.image_url AS work_image_url
FROM footprints f
JOIN works w ON w.id = f.work_id
WHERE (sqlc.narg(date_from) IS NULL OR f.occurred_date >= sqlc.narg(date_from))
  AND (sqlc.narg(date_to) IS NULL OR f.occurred_date <= sqlc.narg(date_to))
  AND (sqlc.narg(work_id) IS NULL OR f.work_id = sqlc.narg(work_id))
ORDER BY f.occurred_date DESC, f.occurred_at DESC, f.id DESC;

-- name: UpdateFootprintDate :one
UPDATE footprints
SET occurred_date = ?, occurred_at = ?
WHERE id = ?
RETURNING *;

-- name: DeleteFootprint :execrows
DELETE FROM footprints WHERE id = ?;

-- name: GetFootprintYearSummary :one
SELECT
    CAST(COALESCE(COUNT(DISTINCT CASE WHEN kind = 'work_completed' THEN work_id END), 0) AS INTEGER) AS works_completed,
    CAST(COALESCE(SUM(CASE WHEN kind = 'episode_watched' THEN 1 ELSE 0 END), 0) AS INTEGER) AS episodes_watched,
    CAST(COALESCE(COUNT(DISTINCT occurred_date), 0) AS INTEGER) AS active_days
FROM footprints
WHERE occurred_date >= sqlc.arg(date_from) AND occurred_date <= sqlc.arg(date_to);

-- name: ListFootprintYears :many
SELECT DISTINCT CAST(substr(occurred_date, 1, 4) AS INTEGER) AS year
FROM footprints
ORDER BY year DESC;
