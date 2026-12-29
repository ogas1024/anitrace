-- name: EnqueueJob :one
INSERT INTO jobs (id, kind, dedupe_key, payload_json, state, attempts, max_attempts, run_after, created_at, updated_at)
VALUES (?, ?, ?, ?, 'queued', 0, ?, ?, ?, ?)
ON CONFLICT(dedupe_key) WHERE dedupe_key IS NOT NULL AND state = 'queued' DO UPDATE SET
    payload_json = excluded.payload_json,
    max_attempts = excluded.max_attempts,
    run_after = excluded.run_after,
    attempts = 0,
    last_error = NULL,
    updated_at = excluded.updated_at
RETURNING *;

-- name: ClaimNextJob :one
UPDATE jobs
SET
    state = 'running',
    attempts = attempts + 1,
    updated_at = sqlc.arg(now)
WHERE id = (
    SELECT j.id FROM jobs j
    WHERE j.state = 'queued' AND j.run_after <= sqlc.arg(now)
    ORDER BY j.run_after ASC, j.created_at ASC
    LIMIT 1
)
RETURNING *;

-- name: MarkJobSucceeded :exec
UPDATE jobs
SET state = 'succeeded', last_error = NULL, updated_at = ?
WHERE id = ?;

-- name: RescheduleJob :exec
UPDATE jobs
SET state = 'queued', run_after = ?, last_error = ?, updated_at = ?
WHERE id = ?;

-- name: MarkJobFailed :exec
UPDATE jobs
SET state = 'failed', last_error = ?, updated_at = ?
WHERE id = ?;

-- name: RecoverRunningJobs :execrows
UPDATE jobs
SET state = 'queued', updated_at = ?
WHERE state = 'running';

-- name: GetJobByID :one
SELECT * FROM jobs WHERE id = ? LIMIT 1;

-- name: ListRecentJobs :many
SELECT * FROM jobs ORDER BY updated_at DESC LIMIT ?;
