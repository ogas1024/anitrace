package worker

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"sync"
	"time"

	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

// HandlerFunc processes a single persistent job payload.
type HandlerFunc func(ctx context.Context, payload json.RawMessage) error

// RetryAfterError lets handlers (e.g. Bangumi 429) override exponential backoff delay.
type RetryAfterError struct {
	Delay time.Duration
	Err   error
}

func (e *RetryAfterError) Error() string {
	if e.Err != nil {
		return e.Err.Error()
	}
	return fmt.Sprintf("retry after %s", e.Delay)
}

func (e *RetryAfterError) Unwrap() error {
	return e.Err
}

// PermanentError marks a job failure as non-retryable.
type PermanentError struct {
	Err error
}

func (e *PermanentError) Error() string {
	if e.Err != nil {
		return e.Err.Error()
	}
	return "permanent job error"
}

func (e *PermanentError) Unwrap() error {
	return e.Err
}

// EnqueueParams configures a job to be enqueued into SQLite.
type EnqueueParams struct {
	Kind        string
	DedupeKey   string
	Payload     any
	MaxAttempts int64
	RunAfter    time.Time
}

// Options tunes worker polling and backoff behavior.
type Options struct {
	PollInterval time.Duration
	BaseBackoff  time.Duration
	MaxBackoff   time.Duration
	Logger       *slog.Logger
	Now          func() time.Time
}

// Queue is a SQLite-backed persistent worker queue with dedupe_key coalescing,
// exponential backoff retries, crash recovery, and graceful shutdown.
type Queue struct {
	store        *store.Store
	pollInterval time.Duration
	baseBackoff  time.Duration
	maxBackoff   time.Duration
	logger       *slog.Logger
	now          func() time.Time

	mu       sync.RWMutex
	handlers map[string]HandlerFunc
	wakeCh   chan struct{}
}

// NewQueue creates a new persistent worker queue backed by st.
func NewQueue(st *store.Store, opts Options) *Queue {
	poll := opts.PollInterval
	if poll <= 0 {
		poll = 250 * time.Millisecond
	}
	base := opts.BaseBackoff
	if base <= 0 {
		base = 2 * time.Second
	}
	maxB := opts.MaxBackoff
	if maxB <= 0 {
		maxB = 15 * time.Minute
	}
	logger := opts.Logger
	if logger == nil {
		logger = slog.Default()
	}
	nowFn := opts.Now
	if nowFn == nil {
		nowFn = func() time.Time { return time.Now().UTC() }
	}
	return &Queue{
		store:        st,
		pollInterval: poll,
		baseBackoff:  base,
		maxBackoff:   maxB,
		logger:       logger,
		now:          nowFn,
		handlers:     make(map[string]HandlerFunc),
		wakeCh:       make(chan struct{}, 1),
	}
}

// Register binds a handler function to a job kind.
func (q *Queue) Register(kind string, fn HandlerFunc) {
	q.mu.Lock()
	defer q.mu.Unlock()
	q.handlers[kind] = fn
}

// Enqueue inserts a job or coalesces it into an existing queued job with the same dedupe_key.
func (q *Queue) Enqueue(ctx context.Context, params EnqueueParams) (sqlcgen.Job, error) {
	job, err := q.EnqueueTx(ctx, q.store.Writer(), params)
	if err != nil {
		return sqlcgen.Job{}, err
	}
	q.Wake()
	return job, nil
}

// EnqueueTx inserts or coalesces a job using the provided sqlc Queries (typically inside a WriteTx).
// Callers must invoke Wake() after the enclosing transaction commits.
func (q *Queue) EnqueueTx(ctx context.Context, queries *sqlcgen.Queries, params EnqueueParams) (sqlcgen.Job, error) {
	if params.Kind == "" {
		return sqlcgen.Job{}, fmt.Errorf("%w: job kind is required", domain.ErrInvalidArgument)
	}
	rawPayload, err := json.Marshal(params.Payload)
	if err != nil {
		return sqlcgen.Job{}, fmt.Errorf("marshal job payload: %w", err)
	}
	if len(rawPayload) == 0 || string(rawPayload) == "null" {
		rawPayload = []byte("{}")
	}

	maxAttempts := params.MaxAttempts
	if maxAttempts <= 0 {
		maxAttempts = 8
	}
	now := q.now().UTC()
	runAfter := params.RunAfter
	if runAfter.IsZero() {
		runAfter = now
	}

	var dedupeKey *string
	if params.DedupeKey != "" {
		k := params.DedupeKey
		dedupeKey = &k
	}

	job, err := queries.EnqueueJob(ctx, sqlcgen.EnqueueJobParams{
		ID:          domain.NewID(domain.PrefixJob),
		Kind:        params.Kind,
		DedupeKey:   dedupeKey,
		PayloadJson: string(rawPayload),
		MaxAttempts: maxAttempts,
		RunAfter:    runAfter.UTC().Format(time.RFC3339Nano),
		CreatedAt:   now.Format(time.RFC3339Nano),
		UpdatedAt:   now.Format(time.RFC3339Nano),
	})
	if err != nil {
		return sqlcgen.Job{}, fmt.Errorf("enqueue job: %w", err)
	}
	return job, nil
}

// ListRecent returns the most recently updated jobs for diagnostics and settings UI.
func (q *Queue) ListRecent(ctx context.Context, limit int64) ([]sqlcgen.Job, error) {
	if limit <= 0 || limit > 100 {
		limit = 20
	}
	return q.store.Reader().ListRecentJobs(ctx, limit)
}

// Wake nudges the background worker loop to check for ready jobs immediately.
func (q *Queue) Wake() {
	select {
	case q.wakeCh <- struct{}{}:
	default:
	}
}

// Recover moves any jobs left in "running" state (from an unclean shutdown) back to "queued".
func (q *Queue) Recover(ctx context.Context) (int64, error) {
	return q.store.Writer().RecoverRunningJobs(ctx, q.now().UTC().Format(time.RFC3339Nano))
}

// Run starts the worker polling loop and blocks until ctx is canceled.
// Any in-flight job finishes before Run returns.
func (q *Queue) Run(ctx context.Context) error {
	if recovered, err := q.Recover(ctx); err != nil {
		q.logger.Error("failed to recover running jobs", "err", err)
	} else if recovered > 0 {
		q.logger.Info("recovered interrupted jobs", "count", recovered)
	}

	ticker := time.NewTicker(q.pollInterval)
	defer ticker.Stop()

	for {
		for {
			if ctx.Err() != nil {
				return nil
			}
			processed, err := q.ProcessOne(ctx)
			if err != nil {
				if ctx.Err() != nil {
					return nil
				}
				q.logger.Error("worker process error", "err", err)
				break
			}
			if !processed {
				break
			}
		}

		select {
		case <-ctx.Done():
			return nil
		case <-q.wakeCh:
		case <-ticker.C:
		}
	}
}

// ProcessOne claims and executes at most one ready job. Returns (true, nil) if a job was processed.
func (q *Queue) ProcessOne(ctx context.Context) (bool, error) {
	nowStr := q.now().UTC().Format(time.RFC3339Nano)
	job, err := q.store.Writer().ClaimNextJob(ctx, nowStr)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return false, nil
		}
		return false, fmt.Errorf("claim next job: %w", err)
	}

	q.mu.RLock()
	handler, ok := q.handlers[job.Kind]
	q.mu.RUnlock()

	if !ok {
		errMsg := fmt.Sprintf("no handler registered for job kind %q", job.Kind)
		_ = q.store.Writer().MarkJobFailed(context.WithoutCancel(ctx), sqlcgen.MarkJobFailedParams{
			LastError: &errMsg,
			UpdatedAt: q.now().UTC().Format(time.RFC3339Nano),
			ID:        job.ID,
		})
		return true, nil
	}

	runErr := handler(ctx, json.RawMessage(job.PayloadJson))
	doneAt := q.now().UTC()
	// Persist completion state even if ctx was canceled mid-shutdown.
	persistCtx := context.WithoutCancel(ctx)

	if runErr == nil {
		if err := q.store.Writer().MarkJobSucceeded(persistCtx, sqlcgen.MarkJobSucceededParams{
			UpdatedAt: doneAt.Format(time.RFC3339Nano),
			ID:        job.ID,
		}); err != nil {
			return true, fmt.Errorf("mark job succeeded: %w", err)
		}
		return true, nil
	}

	errMsg := runErr.Error()
	var permErr *PermanentError
	if errors.As(runErr, &permErr) || job.Attempts >= job.MaxAttempts {
		if err := q.store.Writer().MarkJobFailed(persistCtx, sqlcgen.MarkJobFailedParams{
			LastError: &errMsg,
			UpdatedAt: doneAt.Format(time.RFC3339Nano),
			ID:        job.ID,
		}); err != nil {
			return true, fmt.Errorf("mark job failed: %w", err)
		}
		return true, nil
	}

	delay := q.backoffDelay(job.Attempts)
	var retryAfter *RetryAfterError
	if errors.As(runErr, &retryAfter) && retryAfter.Delay > 0 {
		delay = retryAfter.Delay
	}
	nextRun := doneAt.Add(delay)

	if err := q.store.Writer().RescheduleJob(persistCtx, sqlcgen.RescheduleJobParams{
		RunAfter:  nextRun.Format(time.RFC3339Nano),
		LastError: &errMsg,
		UpdatedAt: doneAt.Format(time.RFC3339Nano),
		ID:        job.ID,
	}); err != nil {
		return true, fmt.Errorf("reschedule job: %w", err)
	}
	return true, nil
}

func (q *Queue) backoffDelay(attempts int64) time.Duration {
	if attempts < 1 {
		attempts = 1
	}
	shift := attempts - 1
	if shift > 10 {
		shift = 10
	}
	d := q.baseBackoff << shift
	if d > q.maxBackoff {
		return q.maxBackoff
	}
	return d
}
