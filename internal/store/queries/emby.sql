-- name: UpsertEmbyItem :exec
INSERT INTO emby_items (
    server_id, item_id, kind, parent_id, series_id, name, original_name,
    year, premiere_date, tmdb_id, season_number, episode_number,
    episode_number_end, is_actual, user_played, synced_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?,
    ?, ?, ?, ?
)
ON CONFLICT(server_id, item_id) DO UPDATE SET
    kind = excluded.kind,
    parent_id = excluded.parent_id,
    series_id = excluded.series_id,
    name = excluded.name,
    original_name = excluded.original_name,
    year = excluded.year,
    premiere_date = excluded.premiere_date,
    tmdb_id = excluded.tmdb_id,
    season_number = excluded.season_number,
    episode_number = excluded.episode_number,
    episode_number_end = excluded.episode_number_end,
    is_actual = excluded.is_actual,
    synced_at = excluded.synced_at;

-- name: DeleteStaleEmbyItems :exec
DELETE FROM emby_items
WHERE server_id = ? AND synced_at < ?;

-- name: DeleteEmbyItemsByServer :exec
DELETE FROM emby_items WHERE server_id = ?;

-- name: GetEmbyItem :one
SELECT * FROM emby_items
WHERE server_id = ? AND item_id = ?
LIMIT 1;

-- name: ListEmbyItemsByServer :many
SELECT * FROM emby_items
WHERE server_id = ?
ORDER BY kind ASC, series_id ASC, season_number ASC, episode_number ASC, item_id ASC;

-- name: ListEmbyCatalogItems :many
SELECT * FROM emby_items
WHERE server_id = ?
  AND kind IN ('movie', 'series')
  AND (sqlc.narg(kind_filter) IS NULL OR kind = sqlc.narg(kind_filter))
  AND (sqlc.narg(like_pattern) IS NULL OR name LIKE sqlc.narg(like_pattern) OR original_name LIKE sqlc.narg(like_pattern))
ORDER BY name ASC, item_id ASC
LIMIT sqlc.arg(page_limit);

-- name: ListEmbySeasonsBySeries :many
SELECT
    s.server_id,
    s.item_id,
    s.series_id,
    s.name,
    s.season_number,
    s.premiere_date,
    CAST((SELECT COUNT(*) FROM emby_items e WHERE e.server_id = s.server_id AND e.kind = 'episode' AND e.parent_id = s.item_id AND e.is_actual = 1) AS INTEGER) AS actual_episode_count
FROM emby_items s
WHERE s.server_id = ?
  AND s.series_id = ?
  AND s.kind = 'season'
ORDER BY COALESCE(s.season_number, 999999) ASC, s.item_id ASC;

-- name: ListEmbyEpisodesBySeason :many
SELECT * FROM emby_items
WHERE server_id = ?
  AND parent_id = ?
  AND kind = 'episode'
ORDER BY COALESCE(episode_number, 999999) ASC, item_id ASC;

-- name: SetEmbyItemUserPlayed :exec
UPDATE emby_items
SET user_played = ?
WHERE server_id = ? AND item_id = ?;

-- name: ResetAllEmbyUserPlayed :exec
UPDATE emby_items
SET user_played = 0
WHERE server_id = ?;

-- name: ListEmbyPlayedItemIDs :many
SELECT item_id FROM emby_items
WHERE server_id = ? AND user_played = 1;

-- name: InsertMediaBinding :one
INSERT INTO media_bindings (
    id, work_id, server_id, emby_item_id, kind, tmdb_id,
    season_number, episode_start, episode_end, source, confirmed_at
) VALUES (
    ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?
)
RETURNING *;

-- name: ListMediaBindingsByWorkID :many
SELECT * FROM media_bindings
WHERE work_id = ?
ORDER BY source DESC, season_number ASC, episode_start ASC, id ASC;

-- name: ListMediaBindingsByServer :many
SELECT * FROM media_bindings
WHERE server_id = ?
ORDER BY work_id ASC, season_number ASC, episode_start ASC, id ASC;

-- name: ListMediaBindingsByEmbyItem :many
SELECT * FROM media_bindings
WHERE server_id = ? AND emby_item_id = ?
ORDER BY episode_start ASC, id ASC;

-- name: DeleteAutoMediaBindingsByWorkID :exec
DELETE FROM media_bindings
WHERE work_id = ? AND source = 'auto';

-- name: DeleteMediaBindingsByWorkID :exec
DELETE FROM media_bindings
WHERE work_id = ?;

-- name: DeleteMediaBindingByID :execrows
DELETE FROM media_bindings
WHERE id = ? AND work_id = ?;
