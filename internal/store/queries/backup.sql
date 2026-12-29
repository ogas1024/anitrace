-- name: ListAllWorksForBackup :many
SELECT * FROM works
ORDER BY id ASC;

-- name: ListAllEpisodesForBackup :many
SELECT * FROM episodes
ORDER BY id ASC;

-- name: ListAllResourceNotesForBackup :many
SELECT * FROM resource_notes
ORDER BY work_id ASC;

-- name: ListAllMediaBindingsForBackup :many
SELECT * FROM media_bindings
ORDER BY id ASC;

-- name: ListAllFootprintsForBackup :many
SELECT * FROM footprints
ORDER BY id ASC;

-- name: CountBackupDomainRows :one
SELECT
    (SELECT COUNT(*) FROM works) AS works_count,
    (SELECT COUNT(*) FROM episodes) AS episodes_count,
    (SELECT COUNT(*) FROM resource_notes) AS resource_notes_count,
    (SELECT COUNT(*) FROM media_bindings) AS media_bindings_count,
    (SELECT COUNT(*) FROM footprints) AS footprints_count;

-- name: InsertWorkForRestore :exec
INSERT INTO works (
    id, bangumi_subject_id, name, name_cn, image_url, summary, air_date,
    total_episodes, score, rank, status, collected_at, bangumi_updated_at,
    tmdb_override, tmdb_resolved, media_status, created_at, updated_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?
);

-- name: InsertEpisodeForRestore :exec
INSERT INTO episodes (
    id, work_id, bangumi_episode_id, ep_type, sort, name, name_cn, air_date, status, updated_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
);

-- name: InsertResourceNoteForRestore :exec
INSERT INTO resource_notes (
    work_id, source_url, source_title, tags_json, note, updated_at
) VALUES (
    ?, ?, ?, ?, ?, ?
);

-- name: InsertMediaBindingForRestore :exec
INSERT INTO media_bindings (
    id, work_id, server_id, emby_item_id, kind, tmdb_id,
    season_number, episode_start, episode_end, source, confirmed_at
) VALUES (
    ?, ?, ?, ?, ?, ?,
    ?, ?, ?, ?, ?
);

-- name: InsertFootprintForRestore :exec
INSERT INTO footprints (
    id, work_id, kind, episode_id, episode_sort, occurred_date, occurred_at, source, created_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?, ?, ?
);
