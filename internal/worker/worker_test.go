package worker_test

import (
	"context"
	"encoding/json"
	"errors"
	"path/filepath"
	"sync/atomic"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/worker"
)

func openTestStore(t *testing.T) *store.Store {
	t.Helper()
	st, err := store.Open(context.Background(), filepath.Join(t.TempDir(), "worker.db"))
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })
	return st
}

func TestQueueDedupeCoalescing(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	st := openTestStore(t)

	q := worker.NewQueue(st, worker.Options{})
	var seen []string
	q.Register("bangumi_write", func(_ context.Context, payload json.RawMessage) error {
		var p struct {
			Status string `json:"status"`
		}
		if err := json.Unmarshal(payload, &p); err != nil {
			return err
		}
		seen = append(seen, p.Status)
		return nil
	})

	j1, err := q.Enqueue(ctx, worker.EnqueueParams{
		Kind:      "bangumi_write",
		DedupeKey: "work:42",
		Payload:   map[string]string{"status": "watching"},
	})
	if err != nil {
		t.Fatalf("Enqueue 1 error = %v", err)
	}
	j2, err := q.Enqueue(ctx, worker.EnqueueParams{
		Kind:      "bangumi_write",
		DedupeKey: "work:42",
		Payload:   map[string]string{"status": "completed"},
	})
	if err != nil {
		t.Fatalf("Enqueue 2 error = %v", err)
	}
	if j1.ID != j2.ID {
		t.Fatalf("expected coalesced job ID %q, got %q", j1.ID, j2.ID)
	}

	processed, err := q.ProcessOne(ctx)
	if err != nil || !processed {
		t.Fatalf("ProcessOne() = (%v, %v), want (true, nil)", processed, err)
	}
	processed2, err := q.ProcessOne(ctx)
	if err != nil || processed2 {
		t.Fatalf("second ProcessOne() = (%v, %v), want (false, nil)", processed2, err)
	}
	if len(seen) != 1 || seen[0] != "completed" {
		t.Fatalf("seen payloads = %v, want [completed]", seen)
	}
}

func TestQueueBackoffRetryAndRecovery(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	st := openTestStore(t)

	now := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)
	q := worker.NewQueue(st, worker.Options{
		BaseBackoff: 5 * time.Second,
		MaxBackoff:  1 * time.Minute,
		Now:         func() time.Time { return now },
	})

	var calls atomic.Int32
	q.Register("flaky", func(_ context.Context, _ json.RawMessage) error {
		if calls.Add(1) == 1 {
			return errors.New("temporary network error")
		}
		return nil
	})

	job, err := q.Enqueue(ctx, worker.EnqueueParams{
		Kind:        "flaky",
		Payload:     map[string]int{"x": 1},
		MaxAttempts: 3,
	})
	if err != nil {
		t.Fatalf("Enqueue() error = %v", err)
	}

	// Attempt 1 fails and reschedules +5s.
	if processed, err := q.ProcessOne(ctx); err != nil || !processed {
		t.Fatalf("attempt 1 ProcessOne() = (%v, %v)", processed, err)
	}
	got, err := st.Reader().GetJobByID(ctx, job.ID)
	if err != nil {
		t.Fatalf("GetJobByID() error = %v", err)
	}
	if got.State != "queued" || got.Attempts != 1 || got.LastError == nil {
		t.Fatalf("unexpected state after failure: %+v", got)
	}

	// Not ready yet at +4s.
	now = now.Add(4 * time.Second)
	if processed, err := q.ProcessOne(ctx); err != nil || processed {
		t.Fatalf("expected no ready job at +4s, got (%v, %v)", processed, err)
	}

	// Ready at +5s, succeeds on attempt 2.
	now = now.Add(1 * time.Second)
	if processed, err := q.ProcessOne(ctx); err != nil || !processed {
		t.Fatalf("attempt 2 ProcessOne() = (%v, %v)", processed, err)
	}
	got2, err := st.Reader().GetJobByID(ctx, job.ID)
	if err != nil {
		t.Fatalf("GetJobByID() after success error = %v", err)
	}
	if got2.State != "succeeded" || got2.Attempts != 2 {
		t.Fatalf("unexpected state after success: %+v", got2)
	}
}

func TestQueueGracefulShutdown(t *testing.T) {
	t.Parallel()
	st := openTestStore(t)

	q := worker.NewQueue(st, worker.Options{PollInterval: 10 * time.Millisecond})
	doneCh := make(chan struct{})
	q.Register("ping", func(_ context.Context, _ json.RawMessage) error {
		close(doneCh)
		return nil
	})

	runCtx, cancel := context.WithCancel(context.Background())
	errCh := make(chan error, 1)
	go func() {
		errCh <- q.Run(runCtx)
	}()

	if _, err := q.Enqueue(context.Background(), worker.EnqueueParams{Kind: "ping"}); err != nil {
		t.Fatalf("Enqueue() error = %v", err)
	}

	select {
	case <-doneCh:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for worker to process ping job")
	}

	cancel()
	select {
	case err := <-errCh:
		if err != nil {
			t.Fatalf("Run() returned error on cancel: %v", err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for graceful shutdown")
	}
}
