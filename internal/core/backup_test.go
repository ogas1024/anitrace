package core_test

import (
	"context"
	"encoding/json"
	"errors"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

func i64Ptr(v int64) *int64     { return &v }
func f64Ptr(v float64) *float64 { return &v }

func TestBackupExportRestoreAndExcludesSecrets(t *testing.T) {
	ctx := context.Background()
	now := time.Date(2026, 5, 10, 14, 30, 0, 0, time.UTC)

	srcDB := filepath.Join(t.TempDir(), "src.db")
	st, err := store.Open(ctx, srcDB)
	if err != nil {
		t.Fatalf("open src store: %v", err)
	}
	defer func() { _ = st.Close() }()

	box, err := crypto.NewBox("0123456789abcdef0123456789abcdef")
	if err != nil {
		t.Fatalf("new box: %v", err)
	}
	authSvc := core.NewAuthService(st, core.AuthOptions{Now: func() time.Time { return now }})
	settingsSvc := core.NewSettingsService(st, box)
	backupSvc := core.NewBackupService(st, core.BackupOptions{
		AppVersion: "0.7.0-test",
		Now:        func() time.Time { return now },
	})

	sess, err := authSvc.SetupAdmin(ctx, "admin", "SuperSecretPassword123!")
	if err != nil {
		t.Fatalf("setup admin: %v", err)
	}
	roTok, err := authSvc.CreateAPIToken(ctx, sess.Principal, "cli-ro", domain.ScopeReadOnly)
	if err != nil {
		t.Fatalf("create ro token: %v", err)
	}
	rwTok, err := authSvc.CreateAPIToken(ctx, sess.Principal, "cli-rw", domain.ScopeReadWrite)
	if err != nil {
		t.Fatalf("create rw token: %v", err)
	}

	// Store sensitive proxy credentials in app_settings to ensure they never leak.
	proxyURL := "http://proxyuser:SECRET_PROXY_PASS_999@127.0.0.1:7890"
	useTrue := true
	if _, err := settingsSvc.UpdateSettings(ctx, sess.Principal, core.UpdateSettingsInput{
		ShowBangumiRating: &useTrue,
		ProxyURL:          &proxyURL,
		UseForBangumi:     &useTrue,
	}); err != nil {
		t.Fatalf("update settings: %v", err)
	}

	// Seed rich domain records: 2 works, 2 episodes, 1 resource note, 2 media bindings (auto+manual), 2 footprints.
	statusWatching := string(domain.StatusWatching)
	statusWish := string(domain.StatusWish)
	nowStr := now.Format(time.RFC3339Nano)
	work1ID := domain.NewID(domain.PrefixWork)
	work2ID := domain.NewID(domain.PrefixWork)
	ep1ID := domain.NewID(domain.PrefixEpisode)
	ep2ID := domain.NewID(domain.PrefixEpisode)
	mb1ID := domain.NewID(domain.PrefixBinding)
	mb2ID := domain.NewID(domain.PrefixBinding)
	fp1ID := domain.NewID(domain.PrefixFootpr)
	fp2ID := domain.NewID(domain.PrefixFootpr)

	err = st.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		if err := q.InsertWorkForRestore(ctx, sqlcgen.InsertWorkForRestoreParams{
			ID:               work1ID,
			BangumiSubjectID: 400602,
			Name:             "Sousou no Frieren",
			NameCn:           "葬送的芙莉莲",
			ImageUrl:         "https://lain.bgm.tv/pic/cover/l/frieren.jpg",
			Summary:          "Adventure after the hero's journey",
			AirDate:          "2023-09-29",
			TotalEpisodes:    28,
			Score:            f64Ptr(8.9),
			Rank:             i64Ptr(12),
			Status:           &statusWatching,
			CollectedAt:      &nowStr,
			BangumiUpdatedAt: &nowStr,
			TmdbOverride:     strPtr("tv:209867"),
			TmdbResolved:     strPtr("tv:209867"),
			MediaStatus:      string(domain.MediaInLibrary),
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertWorkForRestore(ctx, sqlcgen.InsertWorkForRestoreParams{
			ID:               work2ID,
			BangumiSubjectID: 425998,
			Name:             "Dungeon Meshi",
			NameCn:           "迷宫饭",
			ImageUrl:         "https://lain.bgm.tv/pic/cover/l/meshi.jpg",
			AirDate:          "2024-01-04",
			TotalEpisodes:    24,
			Status:           &statusWish,
			MediaStatus:      string(domain.MediaMissing),
			CreatedAt:        nowStr,
			UpdatedAt:        nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertEpisodeForRestore(ctx, sqlcgen.InsertEpisodeForRestoreParams{
			ID:               ep1ID,
			WorkID:           work1ID,
			BangumiEpisodeID: 130001,
			EpType:           0,
			Sort:             1,
			Name:             "The Journey's End",
			NameCn:           "冒险的终点",
			AirDate:          "2023-09-29",
			Status:           string(domain.EpisodeCompleted),
			UpdatedAt:        nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertEpisodeForRestore(ctx, sqlcgen.InsertEpisodeForRestoreParams{
			ID:               ep2ID,
			WorkID:           work1ID,
			BangumiEpisodeID: 130002,
			EpType:           1,
			Sort:             1,
			Name:             "Special 01",
			Status:           string(domain.EpisodeUncollected),
			UpdatedAt:        nowStr,
		}); err != nil {
			return err
		}
		tags := domain.ResourceTags{
			ReleaseGroups:     []string{"ANi", "LoliHouse"},
			Resolution:        strPtr("1080p"),
			Source:            strPtr("BDRip"),
			VideoCodec:        strPtr("HEVC"),
			VideoBitDepth:     intPtr(10),
			AudioCodecs:       []string{"FLAC"},
			SubtitleLanguages: []string{"zh-Hans", "ja"},
			SubtitleTypes:     []string{"softsub"},
		}
		tagsJSON, _ := json.Marshal(tags)
		if err := q.InsertResourceNoteForRestore(ctx, sqlcgen.InsertResourceNoteForRestoreParams{
			WorkID:      work1ID,
			SourceUrl:   "https://nyaa.si/view/1999999",
			SourceTitle: "[LoliHouse] Sousou no Frieren [BDRip 1080p HEVC-10bit FLAC]",
			TagsJson:    string(tagsJSON),
			Note:        "Archived BD release",
			UpdatedAt:   nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertMediaBindingForRestore(ctx, sqlcgen.InsertMediaBindingForRestoreParams{
			ID:           mb1ID,
			WorkID:       work1ID,
			ServerID:     "srv-1",
			EmbyItemID:   "season-1",
			Kind:         string(domain.MediaBindingSeason),
			TmdbID:       "209867",
			SeasonNumber: i64Ptr(1),
			EpisodeStart: i64Ptr(1),
			EpisodeEnd:   i64Ptr(28),
			Source:       string(domain.MediaBindingManual),
			ConfirmedAt:  nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertMediaBindingForRestore(ctx, sqlcgen.InsertMediaBindingForRestoreParams{
			ID:           mb2ID,
			WorkID:       work1ID,
			ServerID:     "srv-1",
			EmbyItemID:   "season-0",
			Kind:         string(domain.MediaBindingSeason),
			TmdbID:       "209867",
			SeasonNumber: i64Ptr(0),
			Source:       string(domain.MediaBindingAuto),
			ConfirmedAt:  nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertFootprintForRestore(ctx, sqlcgen.InsertFootprintForRestoreParams{
			ID:           fp1ID,
			WorkID:       work1ID,
			Kind:         string(domain.FootprintEpisodeWatched),
			EpisodeID:    &ep1ID,
			EpisodeSort:  f64Ptr(1),
			OccurredDate: "2026-04-01",
			OccurredAt:   "2026-04-01T12:00:00Z",
			Source:       string(domain.FootprintSourceEmby),
			CreatedAt:    nowStr,
		}); err != nil {
			return err
		}
		if err := q.InsertFootprintForRestore(ctx, sqlcgen.InsertFootprintForRestoreParams{
			ID:           fp2ID,
			WorkID:       work1ID,
			Kind:         string(domain.FootprintWorkCompleted),
			OccurredDate: "2026-04-02",
			OccurredAt:   "2026-04-02T20:00:00Z",
			Source:       string(domain.FootprintSourceManual),
			CreatedAt:    nowStr,
		}); err != nil {
			return err
		}
		return nil
	})
	if err != nil {
		t.Fatalf("seed src db: %v", err)
	}

	// Export backup.
	doc, err := backupSvc.Export(ctx)
	if err != nil {
		t.Fatalf("export backup: %v", err)
	}
	if doc.FormatVersion != domain.BackupFormatVersion {
		t.Fatalf("expected format_version %d, got %d", domain.BackupFormatVersion, doc.FormatVersion)
	}

	rawJSON, err := json.Marshal(doc)
	if err != nil {
		t.Fatalf("marshal export: %v", err)
	}
	rawStr := string(rawJSON)
	for _, forbidden := range []string{
		"SuperSecretPassword123!",
		"argon2id",
		sess.Token,
		roTok.Token,
		rwTok.Token,
		roTok.Info.TokenPrefix,
		rwTok.Info.TokenPrefix,
		"SECRET_PROXY_PASS_999",
		"proxyuser",
		"password_hash",
		"encrypted_token",
	} {
		if strings.Contains(rawStr, forbidden) {
			t.Fatalf("exported JSON leaked sensitive string %q", forbidden)
		}
	}

	// Attempt restore into a fresh empty DB.
	dstDB := filepath.Join(t.TempDir(), "dst.db")
	dstStore, err := store.Open(ctx, dstDB)
	if err != nil {
		t.Fatalf("open dst store: %v", err)
	}
	defer func() { _ = dstStore.Close() }()

	dstAuth := core.NewAuthService(dstStore, core.AuthOptions{Now: func() time.Time { return now }})
	dstSess, err := dstAuth.SetupAdmin(ctx, "admin2", "AnotherSecretPass456!")
	if err != nil {
		t.Fatalf("setup dst admin: %v", err)
	}
	dstBackup := core.NewBackupService(dstStore, core.BackupOptions{
		AppVersion: "0.7.0-test",
		Now:        func() time.Time { return now },
	})

	// Bearer API tokens (even read_write) MUST be rejected from full restore.
	rwPrincipal := domain.Principal{Kind: "api_token", TokenID: "tok_1", Scope: domain.ScopeReadWrite}
	if _, err := dstBackup.Restore(ctx, rwPrincipal, doc); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("expected ErrForbidden for bearer token restore, got %v", err)
	}

	// Admin session restores cleanly into empty DB.
	summary, err := dstBackup.Restore(ctx, dstSess.Principal, doc)
	if err != nil {
		t.Fatalf("restore into empty db: %v", err)
	}
	if summary.WorksRestored != 2 || summary.EpisodesRestored != 2 || summary.ResourceNotesRestored != 1 ||
		summary.MediaBindingsRestored != 2 || summary.FootprintsRestored != 2 {
		t.Fatalf("unexpected restore summary: %+v", summary)
	}

	// Re-export from restored DB and assert exact lossless round-trip.
	reExported, err := dstBackup.Export(ctx)
	if err != nil {
		t.Fatalf("re-export restored db: %v", err)
	}
	origBytes, _ := json.Marshal(doc)
	reBytes, _ := json.Marshal(reExported)
	if string(origBytes) != string(reBytes) {
		t.Fatalf("round-trip mismatch:\nwant: %s\ngot:  %s", string(origBytes), string(reBytes))
	}

	// Restoring again into non-empty DB must fail with ErrConflict.
	if _, err := dstBackup.Restore(ctx, dstSess.Principal, doc); !errors.Is(err, domain.ErrConflict) {
		t.Fatalf("expected ErrConflict restoring into non-empty db, got %v", err)
	}

	// FTS5 search works immediately after restore and after RebuildWorksFTS.
	ftsRows, err := dstStore.ListWorksFTS(ctx, store.ListWorksFTSParams{
		FTSQuery: `"芙莉莲"`,
		Limit:    10,
	})
	if err != nil || len(ftsRows) != 1 || ftsRows[0].ID != work1ID {
		t.Fatalf("expected FTS match for 芙莉莲 after restore, got rows=%d err=%v", len(ftsRows), err)
	}
	if err := dstStore.RebuildWorksFTS(ctx); err != nil {
		t.Fatalf("rebuild works_fts: %v", err)
	}
	ftsRows2, err := dstStore.ListWorksFTS(ctx, store.ListWorksFTSParams{
		FTSQuery: `"迷宫饭"`,
		Limit:    10,
	})
	if err != nil || len(ftsRows2) != 1 || ftsRows2[0].ID != work2ID {
		t.Fatalf("expected FTS match for 迷宫饭 after reindex, got rows=%d err=%v", len(ftsRows2), err)
	}
}

func TestBackupRestoreValidationRejections(t *testing.T) {
	ctx := context.Background()
	st, err := store.Open(ctx, ":memory:")
	if err != nil {
		t.Fatalf("open store: %v", err)
	}
	defer func() { _ = st.Close() }()

	backupSvc := core.NewBackupService(st, core.BackupOptions{})
	adminPrincipal := domain.Principal{Kind: "session", UserID: "adm_1", Username: "admin", Scope: domain.ScopeReadWrite}

	baseDoc := func() domain.BackupDocument {
		stWatching := domain.StatusWatching
		return domain.BackupDocument{
			FormatVersion: domain.BackupFormatVersion,
			Works: []domain.BackupWork{
				{
					ID:               "wrk_1",
					BangumiSubjectID: 100,
					Name:             "Test",
					Status:           &stWatching,
					MediaStatus:      domain.MediaMissing,
				},
			},
			Episodes:      []domain.BackupEpisode{},
			ResourceNotes: []domain.BackupResourceNote{},
			MediaBindings: []domain.BackupMediaBinding{},
			Footprints:    []domain.BackupFootprint{},
		}
	}

	cases := []struct {
		name   string
		mutate func(*domain.BackupDocument)
	}{
		{
			name:   "wrong format version",
			mutate: func(d *domain.BackupDocument) { d.FormatVersion = 2 },
		},
		{
			name: "duplicate bangumi_subject_id",
			mutate: func(d *domain.BackupDocument) {
				d.Works = append(d.Works, domain.BackupWork{ID: "wrk_2", BangumiSubjectID: 100, Name: "Dup"})
			},
		},
		{
			name: "dangling episode work_id",
			mutate: func(d *domain.BackupDocument) {
				d.Episodes = append(d.Episodes, domain.BackupEpisode{
					ID: "ep_1", WorkID: "wrk_missing", BangumiEpisodeID: 1, Status: domain.EpisodeCompleted,
				})
			},
		},
		{
			name: "resource url with credentials",
			mutate: func(d *domain.BackupDocument) {
				d.ResourceNotes = append(d.ResourceNotes, domain.BackupResourceNote{
					WorkID: "wrk_1", SourceURL: strPtr("https://user:pass@nyaa.si/view/1"), Tags: domain.NewEmptyResourceTags(),
				})
			},
		},
		{
			name: "reversed media binding episode range",
			mutate: func(d *domain.BackupDocument) {
				d.MediaBindings = append(d.MediaBindings, domain.BackupMediaBinding{
					ID: "bnd_1", WorkID: "wrk_1", ServerID: "s1", EmbyItemID: "sea1",
					Kind: domain.MediaBindingSeason, EpisodeStart: i64Ptr(12), EpisodeEnd: i64Ptr(5),
					Source: domain.MediaBindingManual,
				})
			},
		},
		{
			name: "half episode range",
			mutate: func(d *domain.BackupDocument) {
				d.MediaBindings = append(d.MediaBindings, domain.BackupMediaBinding{
					ID: "bnd_1", WorkID: "wrk_1", ServerID: "s1", EmbyItemID: "sea1",
					Kind: domain.MediaBindingSeason, EpisodeStart: i64Ptr(1),
					Source: domain.MediaBindingManual,
				})
			},
		},
		{
			name: "movie binding with season number",
			mutate: func(d *domain.BackupDocument) {
				d.MediaBindings = append(d.MediaBindings, domain.BackupMediaBinding{
					ID: "bnd_1", WorkID: "wrk_1", ServerID: "s1", EmbyItemID: "mov1",
					Kind: domain.MediaBindingMovie, SeasonNumber: i64Ptr(1),
					Source: domain.MediaBindingManual,
				})
			},
		},
		{
			name: "invalid footprint date",
			mutate: func(d *domain.BackupDocument) {
				d.Footprints = append(d.Footprints, domain.BackupFootprint{
					ID: "fp_1", WorkID: "wrk_1", Kind: domain.FootprintWorkCompleted,
					OccurredDate: "2026-02-30", Source: domain.FootprintSourceManual,
				})
			},
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			doc := baseDoc()
			tc.mutate(&doc)
			if _, err := backupSvc.Restore(ctx, adminPrincipal, doc); !errors.Is(err, domain.ErrValidation) {
				t.Fatalf("case %q: expected ErrValidation, got %v", tc.name, err)
			}
		})
	}
}

func TestAdminResetPasswordRevokesSessions(t *testing.T) {
	ctx := context.Background()
	st, err := store.Open(ctx, ":memory:")
	if err != nil {
		t.Fatalf("open store: %v", err)
	}
	defer func() { _ = st.Close() }()

	authSvc := core.NewAuthService(st, core.AuthOptions{})
	sess, err := authSvc.SetupAdmin(ctx, "owner", "OldPassword123!")
	if err != nil {
		t.Fatalf("setup admin: %v", err)
	}

	resetUser, err := authSvc.AdminResetPassword(ctx, "", "NewStrongPass999!")
	if err != nil {
		t.Fatalf("admin reset password: %v", err)
	}
	if resetUser != "owner" {
		t.Fatalf("expected username owner, got %q", resetUser)
	}

	// Old session must be revoked.
	if _, err := authSvc.AuthenticateSession(ctx, sess.Token); !errors.Is(err, domain.ErrUnauthorized) {
		t.Fatalf("expected old session unauthorized after reset, got %v", err)
	}
	// Old password must fail, new password must succeed.
	if _, err := authSvc.Login(ctx, "127.0.0.1", "owner", "OldPassword123!"); !errors.Is(err, domain.ErrUnauthorized) {
		t.Fatalf("expected old password unauthorized, got %v", err)
	}
	if _, err := authSvc.Login(ctx, "127.0.0.1", "owner", "NewStrongPass999!"); err != nil {
		t.Fatalf("expected login with new password to succeed, got %v", err)
	}
}
