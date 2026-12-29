-- +goose Up

CREATE TABLE admin_users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES admin_users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_sessions_user_id ON sessions(user_id);
CREATE INDEX idx_sessions_expires_at ON sessions(expires_at);

CREATE TABLE api_tokens (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    scope TEXT NOT NULL CHECK (scope IN ('read_only', 'read_write')),
    token_prefix TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    last_used_at TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_api_tokens_revoked_at ON api_tokens(revoked_at);

CREATE TABLE app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE works (
    id TEXT PRIMARY KEY,
    bangumi_subject_id INTEGER NOT NULL UNIQUE,
    name TEXT NOT NULL,
    name_cn TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    air_date TEXT NOT NULL DEFAULT '',
    total_episodes INTEGER NOT NULL DEFAULT 0,
    score REAL,
    rank INTEGER,
    status TEXT CHECK (status IS NULL OR status IN ('wish', 'watching', 'completed', 'on_hold', 'dropped')),
    collected_at TEXT,
    bangumi_updated_at TEXT,
    tmdb_override TEXT,
    tmdb_resolved TEXT,
    media_status TEXT NOT NULL DEFAULT 'unknown' CHECK (media_status IN ('in_library', 'missing', 'ambiguous', 'unknown')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_works_status_media ON works(status, media_status);
CREATE INDEX idx_works_updated_at ON works(updated_at DESC);

CREATE VIRTUAL TABLE works_fts USING fts5(
    name,
    name_cn,
    content='works',
    content_rowid='rowid',
    tokenize='trigram'
);

-- +goose StatementBegin
CREATE TRIGGER works_ai AFTER INSERT ON works BEGIN
    INSERT INTO works_fts(rowid, name, name_cn) VALUES (new.rowid, new.name, new.name_cn);
END;
-- +goose StatementEnd

-- +goose StatementBegin
CREATE TRIGGER works_ad AFTER DELETE ON works BEGIN
    INSERT INTO works_fts(works_fts, rowid, name, name_cn) VALUES ('delete', old.rowid, old.name, old.name_cn);
END;
-- +goose StatementEnd

-- +goose StatementBegin
CREATE TRIGGER works_au AFTER UPDATE OF name, name_cn ON works BEGIN
    INSERT INTO works_fts(works_fts, rowid, name, name_cn) VALUES ('delete', old.rowid, old.name, old.name_cn);
    INSERT INTO works_fts(rowid, name, name_cn) VALUES (new.rowid, new.name, new.name_cn);
END;
-- +goose StatementEnd

CREATE TABLE episodes (
    id TEXT PRIMARY KEY,
    work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    bangumi_episode_id INTEGER NOT NULL UNIQUE,
    ep_type INTEGER NOT NULL DEFAULT 0,
    sort REAL NOT NULL DEFAULT 0,
    name TEXT NOT NULL DEFAULT '',
    name_cn TEXT NOT NULL DEFAULT '',
    air_date TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'uncollected' CHECK (status IN ('uncollected', 'wish', 'completed', 'dropped')),
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_episodes_work_sort ON episodes(work_id, ep_type, sort);

CREATE TABLE resource_notes (
    work_id TEXT PRIMARY KEY REFERENCES works(id) ON DELETE CASCADE,
    source_url TEXT NOT NULL DEFAULT '',
    source_title TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '{}',
    note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE emby_items (
    server_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('movie', 'series', 'season', 'episode')),
    parent_id TEXT,
    series_id TEXT,
    name TEXT NOT NULL,
    original_name TEXT NOT NULL DEFAULT '',
    year INTEGER,
    premiere_date TEXT NOT NULL DEFAULT '',
    tmdb_id TEXT NOT NULL DEFAULT '',
    season_number INTEGER,
    episode_number INTEGER,
    episode_number_end INTEGER,
    is_actual INTEGER NOT NULL DEFAULT 1,
    user_played INTEGER NOT NULL DEFAULT 0,
    synced_at TEXT NOT NULL,
    PRIMARY KEY (server_id, item_id)
);
CREATE INDEX idx_emby_items_series ON emby_items(server_id, series_id, kind);
CREATE INDEX idx_emby_items_tmdb ON emby_items(server_id, kind, tmdb_id);

CREATE TABLE media_bindings (
    id TEXT PRIMARY KEY,
    work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    server_id TEXT NOT NULL,
    emby_item_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('movie', 'season')),
    tmdb_id TEXT NOT NULL DEFAULT '',
    season_number INTEGER,
    episode_start INTEGER,
    episode_end INTEGER,
    source TEXT NOT NULL CHECK (source IN ('auto', 'manual')),
    confirmed_at TEXT NOT NULL
);
CREATE INDEX idx_media_bindings_work ON media_bindings(work_id);
CREATE INDEX idx_media_bindings_emby ON media_bindings(server_id, emby_item_id);

CREATE TABLE footprints (
    id TEXT PRIMARY KEY,
    work_id TEXT NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('episode_watched', 'work_completed')),
    episode_id TEXT,
    episode_sort REAL,
    occurred_date TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('web', 'emby', 'manual')),
    created_at TEXT NOT NULL
);
CREATE INDEX idx_footprints_date ON footprints(occurred_date DESC, occurred_at DESC);
CREATE INDEX idx_footprints_work ON footprints(work_id, occurred_date DESC);

CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    dedupe_key TEXT,
    payload_json TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'failed', 'succeeded')),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 8,
    run_after TEXT NOT NULL,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_jobs_queued_dedupe ON jobs(dedupe_key) WHERE dedupe_key IS NOT NULL AND state = 'queued';
CREATE INDEX idx_jobs_poll ON jobs(state, run_after, created_at);

-- +goose Down
DROP TABLE IF EXISTS jobs;
DROP TABLE IF EXISTS footprints;
DROP TABLE IF EXISTS media_bindings;
DROP TABLE IF EXISTS emby_items;
DROP TABLE IF EXISTS resource_notes;
DROP TABLE IF EXISTS episodes;
DROP TRIGGER IF EXISTS works_au;
DROP TRIGGER IF EXISTS works_ad;
DROP TRIGGER IF EXISTS works_ai;
DROP TABLE IF EXISTS works_fts;
DROP TABLE IF EXISTS works;
DROP TABLE IF EXISTS app_settings;
DROP TABLE IF EXISTS api_tokens;
DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS admin_users;
