-- name: UpsertEpisode :one
INSERT INTO episodes (
    id, work_id, bangumi_episode_id, ep_type, sort, name, name_cn, air_date, status, updated_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
)
ON CONFLICT(bangumi_episode_id) DO UPDATE SET
    ep_type = excluded.ep_type,
    sort = excluded.sort,
    name = CASE WHEN excluded.name != '' THEN excluded.name ELSE episodes.name END,
    name_cn = CASE WHEN excluded.name_cn != '' THEN excluded.name_cn ELSE episodes.name_cn END,
    air_date = CASE WHEN excluded.air_date != '' THEN excluded.air_date ELSE episodes.air_date END,
    status = excluded.status,
    updated_at = excluded.updated_at
RETURNING *;

-- name: ListEpisodesByWorkID :many
SELECT * FROM episodes
WHERE work_id = ?
ORDER BY ep_type ASC, sort ASC, bangumi_episode_id ASC;

-- name: GetEpisodeByID :one
SELECT * FROM episodes WHERE id = ? LIMIT 1;

-- name: UpdateEpisodeStatus :one
UPDATE episodes
SET status = ?, updated_at = ?
WHERE id = ? AND work_id = ?
RETURNING *;

-- name: CountWatchedMainEpisodesByWorkID :one
SELECT COUNT(*) FROM episodes
WHERE work_id = ? AND ep_type = 0 AND status = 'completed';
