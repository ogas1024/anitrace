-- name: CountAdminUsers :one
SELECT COUNT(*) FROM admin_users;

-- name: CreateAdminUser :one
INSERT INTO admin_users (id, username, password_hash, created_at, updated_at)
VALUES (?, ?, ?, ?, ?)
RETURNING *;

-- name: GetAdminUserByUsername :one
SELECT * FROM admin_users WHERE username = ? LIMIT 1;

-- name: GetAdminUserByID :one
SELECT * FROM admin_users WHERE id = ? LIMIT 1;

-- name: ListAdminUsers :many
SELECT * FROM admin_users ORDER BY created_at ASC;

-- name: UpdateAdminPassword :exec
UPDATE admin_users SET password_hash = ?, updated_at = ? WHERE id = ?;

-- name: CreateSession :exec
INSERT INTO sessions (id, user_id, expires_at, created_at)
VALUES (?, ?, ?, ?);

-- name: GetSessionWithUser :one
SELECT
    s.id AS session_id,
    s.user_id,
    s.expires_at,
    u.username
FROM sessions s
JOIN admin_users u ON u.id = s.user_id
WHERE s.id = ?
LIMIT 1;

-- name: DeleteSession :exec
DELETE FROM sessions WHERE id = ?;

-- name: DeleteSessionsByUserID :exec
DELETE FROM sessions WHERE user_id = ?;

-- name: DeleteExpiredSessions :exec
DELETE FROM sessions WHERE expires_at <= ?;

-- name: CreateAPIToken :one
INSERT INTO api_tokens (id, name, scope, token_prefix, token_hash, created_at)
VALUES (?, ?, ?, ?, ?, ?)
RETURNING *;

-- name: GetAPITokenByHash :one
SELECT * FROM api_tokens WHERE token_hash = ? LIMIT 1;

-- name: ListAPITokens :many
SELECT * FROM api_tokens ORDER BY created_at DESC;

-- name: TouchAPIToken :exec
UPDATE api_tokens SET last_used_at = ? WHERE id = ?;

-- name: RevokeAPIToken :execrows
UPDATE api_tokens SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL;
