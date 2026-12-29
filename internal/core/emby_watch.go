package core

import (
	"context"
	"crypto/subtle"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/emby"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
	"github.com/ogas1024/anitrace/internal/worker"
)

// EmbyWebhookInput holds sanitized inbound fields from POST /api/v1/integrations/emby/webhook.
// Raw request bodies, file paths, stream URLs, and auth headers are never stored or logged.
type EmbyWebhookInput struct {
	Token              string // From ?token= query param or secret header
	Event              string
	ServerID           string
	UserID             string
	ItemID             string
	ItemType           string
	PlayedToCompletion *bool
	Played             *bool
}

// TriggerEmbyWatchPoll enqueues an immediate deduplicated Emby UserData.Played poll job.
func (s *EmbyService) TriggerEmbyWatchPoll(ctx context.Context, principal domain.Principal) (domain.JobInfo, error) {
	if !principal.CanWrite() {
		return domain.JobInfo{}, domain.ErrForbidden
	}
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return domain.JobInfo{}, err
	}
	if cfg.EncryptedAPIKey == "" {
		return domain.JobInfo{}, domain.ErrEmbyNotConfigured
	}
	if !cfg.WatchSyncEnabled || cfg.WatchUserID == "" {
		return domain.JobInfo{}, fmt.Errorf("%w: emby watch sync is not enabled", domain.ErrInvalidArgument)
	}
	if s.queue == nil {
		return domain.JobInfo{}, fmt.Errorf("worker queue not initialized")
	}
	job, err := s.queue.Enqueue(ctx, worker.EnqueueParams{
		Kind:      JobKindEmbyWatchPoll,
		DedupeKey: "emby_watch_poll:active",
		Payload:   map[string]any{"trigger": "manual"},
	})
	if err != nil {
		return domain.JobInfo{}, err
	}
	return toDomainJobInfo(job), nil
}

// RunPeriodicWatchPoll runs a background loop polling Emby UserData.Played every watch_poll_minutes (default 5m).
func (s *EmbyService) RunPeriodicWatchPoll(ctx context.Context) {
	// Check every 1 minute whether the configured watch_poll_minutes interval has elapsed.
	ticker := time.NewTicker(time.Minute)
	defer ticker.Stop()

	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			cfg, err := s.loadStoredEmbyConfig(ctx)
			if err != nil || cfg.EncryptedAPIKey == "" || !cfg.WatchSyncEnabled || cfg.WatchUserID == "" || s.queue == nil {
				continue
			}
			interval := time.Duration(cfg.WatchPollMinutes) * time.Minute
			if interval <= 0 {
				interval = defaultWatchPollMinutes * time.Minute
			}
			if cfg.LastWatchPollAt != "" {
				if lastAt, err := time.Parse(time.RFC3339Nano, cfg.LastWatchPollAt); err == nil {
					if s.now().UTC().Sub(lastAt) < interval {
						continue
					}
				}
			}
			_, err = s.queue.Enqueue(ctx, worker.EnqueueParams{
				Kind:      JobKindEmbyWatchPoll,
				DedupeKey: "emby_watch_poll:active",
				Payload:   map[string]any{"trigger": "periodic"},
			})
			if err != nil {
				s.logger.Warn("failed to enqueue periodic emby watch poll", "err", err)
			}
		}
	}
}

// HandleWebhook authenticates an Emby webhook wakeup via constant-time secret comparison
// (supporting both URL token and Header secret) and immediately enqueues emby_watch_poll.
func (s *EmbyService) HandleWebhook(ctx context.Context, in EmbyWebhookInput) (domain.EmbyWebhookResult, error) {
	cfg, err := s.loadStoredEmbyConfig(ctx)
	if err != nil {
		return domain.EmbyWebhookResult{}, err
	}
	if cfg.EncryptedAPIKey == "" || cfg.EncryptedWebhookSec == "" {
		return domain.EmbyWebhookResult{}, domain.ErrUnauthorized
	}
	expectedSecret, err := s.box.DecryptString(cfg.EncryptedWebhookSec)
	if err != nil || expectedSecret == "" {
		return domain.EmbyWebhookResult{}, domain.ErrUnauthorized
	}
	provided := strings.TrimSpace(in.Token)
	if provided == "" || subtle.ConstantTimeCompare([]byte(provided), []byte(expectedSecret)) != 1 {
		return domain.EmbyWebhookResult{}, domain.ErrUnauthorized
	}

	if !cfg.WatchSyncEnabled || cfg.WatchUserID == "" {
		return domain.EmbyWebhookResult{
			Accepted: true,
			Ignored:  true,
			Reason:   "watch_sync_disabled",
		}, nil
	}

	// Ignore events explicitly from a different server or different Emby user.
	if in.ServerID != "" && cfg.ServerID != "" && in.ServerID != cfg.ServerID {
		return domain.EmbyWebhookResult{
			Accepted: true,
			Ignored:  true,
			Reason:   "server_mismatch",
		}, nil
	}
	if in.UserID != "" && in.UserID != cfg.WatchUserID {
		return domain.EmbyWebhookResult{
			Accepted: true,
			Ignored:  true,
			Reason:   "user_mismatch",
		}, nil
	}

	// Ignore non-completion playback events (start/pause/progress or stop with PlayedToCompletion=false & Played!=true).
	evLower := strings.ToLower(strings.TrimSpace(in.Event))
	switch evLower {
	case "playback.start", "playback.pause", "playback.unpause", "playback.progress":
		return domain.EmbyWebhookResult{
			Accepted: true,
			Ignored:  true,
			Reason:   "non_completion_event",
		}, nil
	case "playback.stop":
		playedTrue := in.Played != nil && *in.Played
		completedFalse := in.PlayedToCompletion != nil && !*in.PlayedToCompletion
		if completedFalse && !playedTrue {
			return domain.EmbyWebhookResult{
				Accepted: true,
				Ignored:  true,
				Reason:   "not_played_to_completion",
			}, nil
		}
	}

	if s.queue != nil {
		if _, err := s.queue.Enqueue(ctx, worker.EnqueueParams{
			Kind:      JobKindEmbyWatchPoll,
			DedupeKey: "emby_watch_poll:active",
			Payload:   map[string]any{"trigger": "webhook", "event": evLower},
		}); err != nil {
			return domain.EmbyWebhookResult{}, err
		}
	}

	return domain.EmbyWebhookResult{
		Accepted: true,
		Enqueued: true,
	}, nil
}

// PollWatchProgress runs one Emby UserData.Played synchronization cycle (one-way: Emby -> AniTrace -> Bangumi).
//   - On first run after enabling watch sync (WatchBaselineDone == false), records currently played items
//     as baseline WITHOUT writing footprints or mutating works/episodes.
//   - On subsequent runs, strictly detects UserData.Played false -> true transitions:
//     ignores Played == false (test playback), counts Played == true (including skipping ED >90%),
//     auto-derives Bangumi episode correspondence from bound season/range, writes source='emby' footprint,
//     enqueues bangumi_write for the episode, and promotes wish/on_hold -> watching (never auto-completing
//     the final episode).
func (s *EmbyService) PollWatchProgress(ctx context.Context) (domain.EmbyWatchPollSummary, error) {
	client, cfg, err := s.newEmbyClient(ctx)
	if err != nil {
		return domain.EmbyWatchPollSummary{}, err
	}
	if !cfg.WatchSyncEnabled || cfg.WatchUserID == "" {
		return domain.EmbyWatchPollSummary{}, nil
	}

	failPoll := func(pollErr error) (domain.EmbyWatchPollSummary, error) {
		cfg.LastWatchPollError = pollErr.Error()
		_ = s.saveStoredEmbyConfig(ctx, cfg)
		return domain.EmbyWatchPollSummary{}, pollErr
	}

	// Ensure we have a library snapshot so emby_items exists to track user_played baseline and bindings.
	existingItems, err := s.store.Reader().ListEmbyItemsByServer(ctx, cfg.ServerID)
	if err != nil {
		return failPoll(err)
	}
	if len(existingItems) == 0 {
		if _, syncErr := s.SyncLibrarySnapshot(ctx); syncErr != nil {
			return failPoll(syncErr)
		}
		cfg, err = s.loadStoredEmbyConfig(ctx)
		if err != nil {
			return domain.EmbyWatchPollSummary{}, err
		}
	}

	libs, err := client.ListLibraries(ctx)
	if err != nil {
		return failPoll(err)
	}
	authorizedIDs, err := resolveAuthorizedLibraries(cfg.LibraryIDs, libs)
	if err != nil {
		return failPoll(err)
	}

	rawPlayed, err := client.ListUserPlayedItems(ctx, cfg.ServerID, cfg.WatchUserID, authorizedIDs)
	if err != nil {
		return failPoll(err)
	}

	// Strictly filter to UserData.Played == true (never treat test playback with Played == false as watched).
	playedItems := make([]emby.Item, 0, len(rawPlayed))
	for _, item := range rawPlayed {
		if item.UserData == nil || !item.UserData.Played {
			continue
		}
		if item.Type != "Movie" && item.Type != "Episode" {
			continue
		}
		playedItems = append(playedItems, item)
	}

	now := s.now().UTC()
	nowStr := now.Format(time.RFC3339Nano)
	summary := domain.EmbyWatchPollSummary{
		PlayedItemsChecked: len(playedItems),
	}

	// --- First-enable baseline (D9 / A08): mark existing played items without creating footprints or Bangumi writes ---
	if !cfg.WatchBaselineDone {
		err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
			if err := q.ResetAllEmbyUserPlayed(ctx, cfg.ServerID); err != nil {
				return err
			}
			for _, item := range playedItems {
				if err := ensureEmbyItemAndMarkPlayedTx(ctx, q, cfg.ServerID, item, nowStr); err != nil {
					return err
				}
			}
			return nil
		})
		if err != nil {
			return failPoll(fmt.Errorf("commit watch baseline: %w", err))
		}
		cfg.WatchBaselineDone = true
		cfg.LastWatchPollAt = nowStr
		cfg.LastWatchPollError = ""
		if err := s.saveStoredEmbyConfig(ctx, cfg); err != nil {
			return domain.EmbyWatchPollSummary{}, err
		}
		summary.BaselineEstablished = true
		return summary, nil
	}

	// --- Incremental false -> true detection ---
	alreadyPlayedRows, err := s.store.Reader().ListEmbyPlayedItemIDs(ctx, cfg.ServerID)
	if err != nil {
		return failPoll(err)
	}
	alreadyPlayed := make(map[string]struct{}, len(alreadyPlayedRows))
	for _, id := range alreadyPlayedRows {
		alreadyPlayed[id] = struct{}{}
	}

	newlyPlayed := make([]emby.Item, 0)
	for _, item := range playedItems {
		if _, seen := alreadyPlayed[item.ID]; !seen {
			newlyPlayed = append(newlyPlayed, item)
		}
	}
	summary.NewlyPlayedItems = len(newlyPlayed)

	enqueuedAny := false
	if len(newlyPlayed) > 0 {
		promotedWorks := make(map[string]bool)
		err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
			for _, item := range newlyPlayed {
				// Record user_played = 1 first so we never double-process this item.
				if err := ensureEmbyItemAndMarkPlayedTx(ctx, q, cfg.ServerID, item, nowStr); err != nil {
					return err
				}

				occurredAt := now
				if item.UserData != nil && item.UserData.LastPlayedDate != "" {
					if parsed := parseEmbyTimestamp(item.UserData.LastPlayedDate); !parsed.IsZero() {
						occurredAt = parsed
					}
				}

				targets, err := resolveEmbyItemToBangumiEpisodesTx(ctx, q, cfg.ServerID, item)
				if err != nil {
					return err
				}

				for _, target := range targets {
					if target.episode.Status != string(domain.EpisodeCompleted) {
						if _, err := q.UpdateEpisodeStatus(ctx, sqlcgen.UpdateEpisodeStatusParams{
							Status:    string(domain.EpisodeCompleted),
							UpdatedAt: nowStr,
							ID:        target.episode.ID,
							WorkID:    target.work.ID,
						}); err != nil {
							return err
						}
						summary.EpisodesMarked++

						if s.footprints != nil {
							epID := target.episode.ID
							epSort := target.episode.Sort
							if _, err := s.footprints.RecordTx(ctx, q, RecordFootprintInput{
								WorkID:      target.work.ID,
								Kind:        domain.FootprintEpisodeWatched,
								EpisodeID:   &epID,
								EpisodeSort: &epSort,
								OccurredAt:  occurredAt,
								Source:      domain.FootprintSourceEmby,
							}); err != nil {
								return err
							}
						}

						if s.queue != nil {
							if _, err := s.queue.EnqueueTx(ctx, q, worker.EnqueueParams{
								Kind:      JobKindBangumiWrite,
								DedupeKey: "bangumi_write:ep:" + target.episode.ID,
								Payload: bangumiWritePayload{
									Action:           "episode",
									WorkID:           target.work.ID,
									BangumiSubjectID: target.work.BangumiSubjectID,
									EpisodeID:        target.episode.ID,
									BangumiEpisodeID: target.episode.BangumiEpisodeID,
									EpisodeStatus:    domain.EpisodeCompleted,
								},
							}); err != nil {
								return err
							}
							enqueuedAny = true
						}
					}

					// D10: Promote wish / on_hold -> watching. NEVER auto-complete to completed on the final episode!
					if target.work.Status != nil && !promotedWorks[target.work.ID] {
						curStatus := domain.CollectionStatus(*target.work.Status)
						if curStatus == domain.StatusWish || curStatus == domain.StatusOnHold {
							watchingStr := string(domain.StatusWatching)
							if _, err := q.UpdateWorkStatus(ctx, sqlcgen.UpdateWorkStatusParams{
								Status:      &watchingStr,
								CollectedAt: &nowStr,
								UpdatedAt:   nowStr,
								ID:          target.work.ID,
							}); err != nil {
								return err
							}
							promotedWorks[target.work.ID] = true
							summary.WorksPromoted++

							if s.queue != nil {
								if _, err := s.queue.EnqueueTx(ctx, q, worker.EnqueueParams{
									Kind:      JobKindBangumiWrite,
									DedupeKey: "bangumi_write:work:" + target.work.ID,
									Payload: bangumiWritePayload{
										Action:           "collection",
										WorkID:           target.work.ID,
										BangumiSubjectID: target.work.BangumiSubjectID,
										CollectionStatus: domain.StatusWatching,
									},
								}); err != nil {
									return err
								}
								enqueuedAny = true
							}
						}
					}
				}
			}
			return nil
		})
		if err != nil {
			return failPoll(fmt.Errorf("commit watch poll updates: %w", err))
		}
	}

	if enqueuedAny && s.queue != nil {
		s.queue.Wake()
	}

	cfg.LastWatchPollAt = nowStr
	cfg.LastWatchPollError = ""
	if err := s.saveStoredEmbyConfig(ctx, cfg); err != nil {
		return domain.EmbyWatchPollSummary{}, err
	}
	return summary, nil
}

func (s *EmbyService) handleEmbyWatchPollJob(ctx context.Context, _ json.RawMessage) error {
	_, err := s.PollWatchProgress(ctx)
	if err == nil {
		return nil
	}
	if errors.Is(err, domain.ErrEmbyNotConfigured) {
		return &worker.PermanentError{Err: err}
	}
	if apiErr, ok := emby.IsAPIError(err); ok {
		if apiErr.IsRateLimited() {
			return &worker.RetryAfterError{Delay: apiErr.RetryAfter, Err: err}
		}
		if apiErr.IsUnauthorized() {
			return &worker.RetryAfterError{Delay: 10 * time.Minute, Err: err}
		}
	}
	return err
}

type resolvedWatchTarget struct {
	work    sqlcgen.Work
	episode sqlcgen.Episode
}

// resolveEmbyItemToBangumiEpisodesTx automatically derives Bangumi episode targets from
// bound Emby movies or bound seasons (+ optional episode_start..episode_end), requiring
// zero manual per-episode mapping.
func resolveEmbyItemToBangumiEpisodesTx(
	ctx context.Context,
	q *sqlcgen.Queries,
	serverID string,
	item emby.Item,
) ([]resolvedWatchTarget, error) {
	switch item.Type {
	case "Movie":
		bindings, err := q.ListMediaBindingsByEmbyItem(ctx, sqlcgen.ListMediaBindingsByEmbyItemParams{
			ServerID:   serverID,
			EmbyItemID: item.ID,
		})
		if err != nil {
			return nil, err
		}
		var out []resolvedWatchTarget
		for _, b := range bindings {
			if b.Kind != string(domain.MediaBindingMovie) {
				continue
			}
			work, err := q.GetWorkByID(ctx, b.WorkID)
			if err != nil {
				if errors.Is(err, sql.ErrNoRows) {
					continue
				}
				return nil, err
			}
			eps, err := q.ListEpisodesByWorkID(ctx, work.ID)
			if err != nil {
				return nil, err
			}
			mainEps := sortedMainEpisodes(eps)
			if len(mainEps) == 1 {
				out = append(out, resolvedWatchTarget{work: work, episode: mainEps[0]})
			}
		}
		return out, nil

	case "Episode":
		seasonID := item.SeasonID
		if seasonID == "" {
			seasonID = item.ParentID
		}
		if seasonID == "" || item.IndexNumber == nil || *item.IndexNumber < 1 {
			return nil, nil
		}
		epStartNum := int64(*item.IndexNumber)
		epEndNum := epStartNum
		if item.IndexNumberEnd != nil && int64(*item.IndexNumberEnd) > epEndNum {
			epEndNum = int64(*item.IndexNumberEnd)
		}

		bindings, err := q.ListMediaBindingsByEmbyItem(ctx, sqlcgen.ListMediaBindingsByEmbyItemParams{
			ServerID:   serverID,
			EmbyItemID: seasonID,
		})
		if err != nil {
			return nil, err
		}

		var out []resolvedWatchTarget
		for _, b := range bindings {
			if b.Kind != string(domain.MediaBindingSeason) {
				continue
			}
			rangeStart := int64(1)
			hasUpperBound := false
			var rangeEnd int64
			if b.EpisodeStart != nil && b.EpisodeEnd != nil {
				rangeStart = *b.EpisodeStart
				rangeEnd = *b.EpisodeEnd
				hasUpperBound = true
			}

			// Determine which Emby episode numbers in this item fall within the binding's range.
			low := maxInt64(epStartNum, rangeStart)
			high := epEndNum
			if hasUpperBound {
				high = minInt64(high, rangeEnd)
			}
			if low > high {
				continue
			}

			work, err := q.GetWorkByID(ctx, b.WorkID)
			if err != nil {
				if errors.Is(err, sql.ErrNoRows) {
					continue
				}
				return nil, err
			}
			eps, err := q.ListEpisodesByWorkID(ctx, work.ID)
			if err != nil {
				return nil, err
			}
			mainEps := sortedMainEpisodes(eps)
			if len(mainEps) == 0 {
				continue
			}

			bySort := make(map[float64]sqlcgen.Episode, len(mainEps))
			for _, ep := range mainEps {
				bySort[ep.Sort] = ep
			}

			for n := low; n <= high; n++ {
				ordinal := int(n - rangeStart) // 0-based episode index within this work
				targetSort := float64(ordinal + 1)
				if ep, ok := bySort[targetSort]; ok {
					out = append(out, resolvedWatchTarget{work: work, episode: ep})
					continue
				}
				// Support Bangumi works with continuous multi-season numbering (e.g. sort 13..24 for Season 2).
				if ordinal >= 0 && ordinal < len(mainEps) && mainEps[0].Sort > 1 {
					out = append(out, resolvedWatchTarget{work: work, episode: mainEps[ordinal]})
				}
			}
		}
		return out, nil

	default:
		return nil, nil
	}
}

func sortedMainEpisodes(eps []sqlcgen.Episode) []sqlcgen.Episode {
	mainEps := make([]sqlcgen.Episode, 0, len(eps))
	for _, ep := range eps {
		if ep.EpType == 0 && ep.Sort >= 1 && math.Trunc(ep.Sort) == ep.Sort {
			mainEps = append(mainEps, ep)
		}
	}
	sort.Slice(mainEps, func(i, j int) bool { return mainEps[i].Sort < mainEps[j].Sort })
	return mainEps
}

func ensureEmbyItemAndMarkPlayedTx(ctx context.Context, q *sqlcgen.Queries, serverID string, item emby.Item, nowStr string) error {
	if _, err := q.GetEmbyItem(ctx, sqlcgen.GetEmbyItemParams{
		ServerID: serverID,
		ItemID:   item.ID,
	}); errors.Is(err, sql.ErrNoRows) {
		if params, ok := embyItemToUpsertParams(serverID, item, nowStr); ok {
			params.UserPlayed = 1
			return q.UpsertEmbyItem(ctx, params)
		}
	}
	return q.SetEmbyItemUserPlayed(ctx, sqlcgen.SetEmbyItemUserPlayedParams{
		UserPlayed: 1,
		ServerID:   serverID,
		ItemID:     item.ID,
	})
}

func parseEmbyTimestamp(raw string) time.Time {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return time.Time{}
	}
	for _, layout := range []string{time.RFC3339Nano, time.RFC3339, "2006-01-02T15:04:05.9999999Z07:00"} {
		if t, err := time.Parse(layout, trimmed); err == nil {
			return t.UTC()
		}
	}
	return time.Time{}
}
