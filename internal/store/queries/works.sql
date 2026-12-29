-- name: UpsertWorkFromBangumi :one
INSERT INTO works (
    id, bangumi_subject_id, name, name_cn, image_url, summary, air_date,
    total_episodes, score, rank, status, collected_at, bangumi_updated_at,
    media_status, created_at, updated_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?, ?,
    'unknown', ?, ?
)
ON CONFLICT(bangumi_subject_id) DO UPDATE SET
    name = CASE WHEN excluded.name != '' THEN excluded.name ELSE works.name END,
    name_cn = CASE WHEN excluded.name_cn != '' THEN excluded.name_cn ELSE works.name_cn END,
    image_url = CASE WHEN excluded.image_url != '' THEN excluded.image_url ELSE works.image_url END,
    summary = CASE WHEN length(excluded.summary) > length(works.summary) THEN excluded.summary ELSE works.summary END,
    air_date = CASE WHEN excluded.air_date != '' THEN excluded.air_date ELSE works.air_date END,
    total_episodes = CASE WHEN excluded.total_episodes > 0 THEN excluded.total_episodes ELSE works.total_episodes END,
    score = COALESCE(excluded.score, works.score),
    rank = COALESCE(excluded.rank, works.rank),
    status = excluded.status,
    collected_at = COALESCE(works.collected_at, excluded.collected_at),
    bangumi_updated_at = COALESCE(excluded.bangumi_updated_at, works.bangumi_updated_at),
    updated_at = excluded.updated_at
RETURNING *;

-- name: GetWorkByID :one
SELECT * FROM works WHERE id = ? LIMIT 1;

-- name: GetWorkByBangumiSubjectID :one
SELECT * FROM works WHERE bangumi_subject_id = ? LIMIT 1;

-- name: ListWorksByBangumiSubjectIDs :many
SELECT * FROM works
WHERE bangumi_subject_id IN (sqlc.slice('subject_ids'));

-- name: UpdateWorkStatus :one
UPDATE works
SET
    status = ?,
    collected_at = COALESCE(collected_at, ?),
    updated_at = ?
WHERE id = ?
RETURNING *;

-- name: ListCollectedBangumiSubjectIDs :many
SELECT bangumi_subject_id FROM works WHERE status IS NOT NULL;

-- name: ClearWorkStatusBySubjectID :exec
UPDATE works
SET status = NULL, updated_at = ?
WHERE bangumi_subject_id = ?;

-- name: ListWorks :many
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
  AND (sqlc.narg(status) IS NULL OR w.status = sqlc.narg(status))
  AND (sqlc.narg(media_status) IS NULL OR w.media_status = sqlc.narg(media_status))
  AND (sqlc.narg(like_pattern) IS NULL OR w.name LIKE sqlc.narg(like_pattern) OR w.name_cn LIKE sqlc.narg(like_pattern))
ORDER BY w.updated_at DESC, w.id DESC
LIMIT sqlc.arg(page_limit) OFFSET sqlc.arg(page_offset);

-- name: CountWorks :one
SELECT COUNT(*) FROM works w
WHERE w.status IS NOT NULL
  AND (sqlc.narg(status) IS NULL OR w.status = sqlc.narg(status))
  AND (sqlc.narg(media_status) IS NULL OR w.media_status = sqlc.narg(media_status))
  AND (sqlc.narg(like_pattern) IS NULL OR w.name LIKE sqlc.narg(like_pattern) OR w.name_cn LIKE sqlc.narg(like_pattern));

-- name: ListRandomWishWorks :many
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
WHERE w.status = 'wish'
ORDER BY RANDOM()
LIMIT ?;

-- name: ListAllCollectedWorks :many
SELECT * FROM works
WHERE status IS NOT NULL
ORDER BY updated_at DESC, id ASC;

-- name: UpdateWorkMediaInfo :exec
UPDATE works
SET
    tmdb_resolved = ?,
    media_status = ?,
    updated_at = ?
WHERE id = ?;

-- name: UpdateWorkTMDBOverride :one
UPDATE works
SET
    tmdb_override = ?,
    updated_at = ?
WHERE id = ?
RETURNING *;

-- name: SetAllWorksMediaStatusUnknown :exec
UPDATE works
SET media_status = 'unknown', updated_at = ?
WHERE status IS NOT NULL;
