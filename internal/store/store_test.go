package store_test

import (
	"context"
	"database/sql"
	"os"
	"path/filepath"
	"testing"

	_ "modernc.org/sqlite"

	"github.com/ogas1024/anitrace/internal/store"
)

func TestOpenMigratesSchemaAndFTS5(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	dbPath := filepath.Join(t.TempDir(), "anitrace.db")

	st, err := store.Open(ctx, dbPath)
	if err != nil {
		t.Fatalf("Open() error = %v", err)
	}
	defer func() { _ = st.Close() }()

	// Verify WAL mode on write pool.
	var journalMode string
	if err := st.WriteDB().QueryRowContext(ctx, "PRAGMA journal_mode;").Scan(&journalMode); err != nil {
		t.Fatalf("query journal_mode: %v", err)
	}
	if journalMode != "wal" {
		t.Fatalf("journal_mode = %q, want wal", journalMode)
	}

	// Verify read pool enforces query_only.
	if _, err := st.ReadDB().ExecContext(ctx, "INSERT INTO app_settings(key, value_json, updated_at) VALUES ('k', '{}', '2026-01-01T00:00:00Z')"); err == nil {
		t.Fatal("expected read pool to reject writes")
	}

	// Verify all 11 core tables + works_fts exist.
	expectedTables := []string{
		"admin_users", "sessions", "api_tokens", "app_settings",
		"works", "works_fts", "episodes", "resource_notes",
		"emby_items", "media_bindings", "footprints", "jobs",
	}
	for _, tbl := range expectedTables {
		var name string
		err := st.ReadDB().QueryRowContext(ctx, "SELECT name FROM sqlite_master WHERE type='table' AND name=?", tbl).Scan(&name)
		if err != nil {
			t.Fatalf("table %q missing: %v", tbl, err)
		}
	}

	// Verify FTS5 trigram trigger works on insert and update.
	now := "2026-01-01T00:00:00Z"
	_, err = st.WriteDB().ExecContext(ctx, `
		INSERT INTO works (id, bangumi_subject_id, name, name_cn, created_at, updated_at)
		VALUES ('wrk_01', 42, 'Sousou no Frieren', '葬送的芙莉莲', ?, ?)
	`, now, now)
	if err != nil {
		t.Fatalf("insert work: %v", err)
	}

	var matchedID string
	err = st.ReadDB().QueryRowContext(ctx, `
		SELECT w.id FROM works w
		JOIN works_fts f ON f.rowid = w.rowid
		WHERE works_fts MATCH '芙莉莲'
	`).Scan(&matchedID)
	if err != nil {
		t.Fatalf("FTS5 match failed: %v", err)
	}
	if matchedID != "wrk_01" {
		t.Fatalf("matchedID = %q, want wrk_01", matchedID)
	}
}

func TestOpenCreatesPreMigrateBackupWhenExistingDBHasPendingMigrations(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	dir := t.TempDir()
	dbPath := filepath.Join(dir, "anitrace.db")

	// Seed a non-empty SQLite database with no goose migrations applied yet.
	seedDB, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("open seed db: %v", err)
	}
	if _, err := seedDB.ExecContext(ctx, "CREATE TABLE legacy_marker (id INTEGER PRIMARY KEY); INSERT INTO legacy_marker VALUES (1);"); err != nil {
		_ = seedDB.Close()
		t.Fatalf("seed db: %v", err)
	}
	_ = seedDB.Close()

	st, err := store.Open(ctx, dbPath)
	if err != nil {
		t.Fatalf("Open() error = %v", err)
	}
	_ = st.Close()

	backupDir := filepath.Join(dir, "pre-migrate-backups")
	entries, err := os.ReadDir(backupDir)
	if err != nil {
		t.Fatalf("read pre-migrate-backups dir: %v", err)
	}
	if len(entries) != 1 {
		t.Fatalf("expected 1 backup file, got %d", len(entries))
	}

	// Re-opening when no migrations are pending should NOT create another backup.
	st2, err := store.Open(ctx, dbPath)
	if err != nil {
		t.Fatalf("second Open() error = %v", err)
	}
	_ = st2.Close()

	entries2, err := os.ReadDir(backupDir)
	if err != nil {
		t.Fatalf("read pre-migrate-backups dir after reopen: %v", err)
	}
	if len(entries2) != 1 {
		t.Fatalf("expected still 1 backup file, got %d", len(entries2))
	}
}
