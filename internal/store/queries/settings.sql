-- name: GetSetting :one
SELECT key, value_json, updated_at FROM app_settings WHERE key = ? LIMIT 1;

-- name: UpsertSetting :exec
INSERT INTO app_settings (key, value_json, updated_at)
VALUES (?, ?, ?)
ON CONFLICT(key) DO UPDATE SET
    value_json = excluded.value_json,
    updated_at = excluded.updated_at;

-- name: DeleteSetting :exec
DELETE FROM app_settings WHERE key = ?;
