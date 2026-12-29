package store

import (
	"context"
	"database/sql"
	"embed"
	"errors"
	"fmt"
	"io/fs"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/pressly/goose/v3"
	_ "modernc.org/sqlite" // Pure Go SQLite driver (CGO_ENABLED=0).

	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

//go:embed migrations/*.sql
var migrationsFS embed.FS

// Store manages the WAL-mode SQLite read/write connection pools and sqlc queries.
type Store struct {
	writeDB *sql.DB
	readDB  *sql.DB
	dbPath  string
}

// Open opens (or creates) the SQLite database at dbPath, automatically snapshots an existing
// database via VACUUM INTO before applying pending migrations, and configures separate
// writer (max 1 conn) and reader (max 4 conns) pools.
func Open(ctx context.Context, dbPath string) (*Store, error) {
	if strings.TrimSpace(dbPath) == "" {
		return nil, errors.New("database path is required")
	}

	isMemory := dbPath == ":memory:" || strings.HasPrefix(dbPath, "file::memory:")
	existedBeforeOpen := false
	if !isMemory {
		dir := filepath.Dir(dbPath)
		if err := os.MkdirAll(dir, 0o750); err != nil {
			return nil, fmt.Errorf("create database directory: %w", err)
		}
		if info, err := os.Stat(dbPath); err == nil && info.Size() > 0 {
			existedBeforeOpen = true
		}
	}

	writeDSN := buildDSN(dbPath, false)
	writeDB, err := sql.Open("sqlite", writeDSN)
	if err != nil {
		return nil, fmt.Errorf("open write sqlite pool: %w", err)
	}
	writeDB.SetMaxOpenConns(1)
	writeDB.SetMaxIdleConns(1)

	if err := writeDB.PingContext(ctx); err != nil {
		_ = writeDB.Close()
		return nil, fmt.Errorf("ping write sqlite pool: %w", err)
	}

	if err := migrateWithBackup(ctx, writeDB, dbPath, !isMemory && existedBeforeOpen); err != nil {
		_ = writeDB.Close()
		return nil, err
	}

	var readDB *sql.DB
	if isMemory {
		// In-memory SQLite without shared cache cannot be opened by a second pool.
		readDB = writeDB
	} else {
		readDSN := buildDSN(dbPath, true)
		readDB, err = sql.Open("sqlite", readDSN)
		if err != nil {
			_ = writeDB.Close()
			return nil, fmt.Errorf("open read sqlite pool: %w", err)
		}
		readDB.SetMaxOpenConns(4)
		readDB.SetMaxIdleConns(4)
		if err := readDB.PingContext(ctx); err != nil {
			_ = readDB.Close()
			_ = writeDB.Close()
			return nil, fmt.Errorf("ping read sqlite pool: %w", err)
		}
	}

	return &Store{
		writeDB: writeDB,
		readDB:  readDB,
		dbPath:  dbPath,
	}, nil
}

func buildDSN(dbPath string, readOnly bool) string {
	if dbPath == ":memory:" || strings.HasPrefix(dbPath, "file:") {
		sep := "?"
		if strings.Contains(dbPath, "?") {
			sep = "&"
		}
		return dbPath + sep + "_pragma=foreign_keys(1)&_pragma=busy_timeout(5000)"
	}

	params := url.Values{}
	params.Add("_pragma", "journal_mode(WAL)")
	params.Add("_pragma", "synchronous(NORMAL)")
	params.Add("_pragma", "foreign_keys(1)")
	params.Add("_pragma", "busy_timeout(5000)")
	params.Add("_pragma", "temp_store(MEMORY)")
	if readOnly {
		params.Add("_pragma", "query_only(1)")
	} else {
		params.Add("_txlock", "immediate")
	}

	u := &url.URL{
		Scheme:   "file",
		Path:     dbPath,
		RawQuery: params.Encode(),
	}
	return u.String()
}

func migrateWithBackup(ctx context.Context, db *sql.DB, dbPath string, shouldBackupIfPending bool) error {
	subFS, err := fs.Sub(migrationsFS, "migrations")
	if err != nil {
		return fmt.Errorf("load embedded migrations: %w", err)
	}

	provider, err := goose.NewProvider(goose.DialectSQLite3, db, subFS)
	if err != nil {
		return fmt.Errorf("create goose provider: %w", err)
	}

	hasPending, err := provider.HasPending(ctx)
	if err != nil {
		return fmt.Errorf("check pending migrations: %w", err)
	}
	if !hasPending {
		return nil
	}

	if shouldBackupIfPending {
		if err := backupBeforeMigrate(ctx, db, dbPath); err != nil {
			return err
		}
	}

	if _, err := provider.Up(ctx); err != nil {
		return fmt.Errorf("apply sqlite migrations: %w", err)
	}
	return nil
}

func backupBeforeMigrate(ctx context.Context, db *sql.DB, dbPath string) error {
	backupDir := filepath.Join(filepath.Dir(dbPath), "pre-migrate-backups")
	if err := os.MkdirAll(backupDir, 0o750); err != nil {
		return fmt.Errorf("create pre-migrate-backups directory: %w", err)
	}
	base := strings.TrimSuffix(filepath.Base(dbPath), filepath.Ext(dbPath))
	filename := fmt.Sprintf("%s-%s.db", base, time.Now().UTC().Format("20060102T150405.000Z"))
	backupPath := filepath.Join(backupDir, filename)

	// SQLite VACUUM INTO takes a string literal for the destination path.
	quoted := "'" + strings.ReplaceAll(backupPath, "'", "''") + "'"
	if _, err := db.ExecContext(ctx, "VACUUM INTO "+quoted); err != nil {
		return fmt.Errorf("pre-migrate VACUUM INTO backup: %w", err)
	}
	return nil
}

// Close closes both read and write database pools.
func (s *Store) Close() error {
	var errs []error
	if s.readDB != nil && s.readDB != s.writeDB {
		if err := s.readDB.Close(); err != nil {
			errs = append(errs, err)
		}
	}
	if s.writeDB != nil {
		if err := s.writeDB.Close(); err != nil {
			errs = append(errs, err)
		}
	}
	return errors.Join(errs...)
}

// Reader returns sqlc Queries backed by the concurrent read pool.
func (s *Store) Reader() *sqlcgen.Queries {
	return sqlcgen.New(s.readDB)
}

// Writer returns sqlc Queries backed by the serialized write pool.
func (s *Store) Writer() *sqlcgen.Queries {
	return sqlcgen.New(s.writeDB)
}

// WriteDB exposes the underlying serialized write *sql.DB for low-level checks/tests.
func (s *Store) WriteDB() *sql.DB {
	return s.writeDB
}

// ReadDB exposes the underlying read *sql.DB for low-level checks/tests.
func (s *Store) ReadDB() *sql.DB {
	return s.readDB
}

// Ping verifies database connectivity.
func (s *Store) Ping(ctx context.Context) error {
	return s.readDB.PingContext(ctx)
}

// WriteTx runs fn inside a serialized SQLite write transaction.
func (s *Store) WriteTx(ctx context.Context, fn func(q *sqlcgen.Queries) error) error {
	tx, err := s.writeDB.BeginTx(ctx, nil)
	if err != nil {
		return fmt.Errorf("begin write tx: %w", err)
	}
	q := sqlcgen.New(tx)
	if err := fn(q); err != nil {
		_ = tx.Rollback()
		return err
	}
	if err := tx.Commit(); err != nil {
		return fmt.Errorf("commit write tx: %w", err)
	}
	return nil
}
