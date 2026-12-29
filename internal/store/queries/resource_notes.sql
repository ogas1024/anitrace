-- name: GetResourceNoteByWorkID :one
SELECT * FROM resource_notes
WHERE work_id = ?
LIMIT 1;

-- name: UpsertResourceNote :one
INSERT INTO resource_notes (
    work_id, source_url, source_title, tags_json, note, updated_at
) VALUES (
    ?, ?, ?, ?, ?, ?
)
ON CONFLICT(work_id) DO UPDATE SET
    source_url = excluded.source_url,
    source_title = excluded.source_title,
    tags_json = excluded.tags_json,
    note = excluded.note,
    updated_at = excluded.updated_at
RETURNING *;
