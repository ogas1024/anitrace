package core_test

import (
	"context"
	"errors"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
)

func openCoreTestStore(t *testing.T) *store.Store {
	t.Helper()
	st, err := store.Open(context.Background(), filepath.Join(t.TempDir(), "core.db"))
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })
	return st
}

func TestAuthSetupLoginRateLimitAndTokens(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	st := openCoreTestStore(t)

	now := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)
	auth := core.NewAuthService(st, core.AuthOptions{
		MaxLoginFail: 3,
		RateWindow:   10 * time.Minute,
		Now:          func() time.Time { return now },
	})

	init, err := auth.IsInitialized(ctx)
	if err != nil || init {
		t.Fatalf("IsInitialized() = (%v, %v), want (false, nil)", init, err)
	}

	// Setup single admin.
	sess, err := auth.SetupAdmin(ctx, "admin", "correct-horse-battery")
	if err != nil {
		t.Fatalf("SetupAdmin() error = %v", err)
	}
	if sess.Token == "" || !sess.Principal.IsSession() {
		t.Fatalf("unexpected setup session: %+v", sess)
	}

	// Second setup must fail.
	if _, err := auth.SetupAdmin(ctx, "other", "another-password-123"); !errors.Is(err, domain.ErrAlreadySetup) {
		t.Fatalf("second SetupAdmin() err = %v, want ErrAlreadySetup", err)
	}

	// Verify session token authenticates.
	p, err := auth.AuthenticateSession(ctx, sess.Token)
	if err != nil || p.Username != "admin" {
		t.Fatalf("AuthenticateSession() = (%+v, %v)", p, err)
	}

	// Trigger rate limit after 3 failed logins.
	for i := 0; i < 3; i++ {
		if _, err := auth.Login(ctx, "198.51.100.1", "admin", "wrong-password"); !errors.Is(err, domain.ErrUnauthorized) {
			t.Fatalf("failed login %d err = %v, want ErrUnauthorized", i+1, err)
		}
	}
	if _, err := auth.Login(ctx, "198.51.100.1", "admin", "correct-horse-battery"); !errors.Is(err, domain.ErrRateLimited) {
		t.Fatalf("4th login err = %v, want ErrRateLimited", err)
	}

	// After window elapses, login succeeds.
	now = now.Add(11 * time.Minute)
	sess2, err := auth.Login(ctx, "198.51.100.1", "admin", "correct-horse-battery")
	if err != nil {
		t.Fatalf("Login after rate window error = %v", err)
	}

	// Issue and verify read_only API token.
	issued, err := auth.CreateAPIToken(ctx, sess2.Principal, "cli-ro", domain.ScopeReadOnly)
	if err != nil {
		t.Fatalf("CreateAPIToken() error = %v", err)
	}
	if !strings.HasPrefix(issued.Token, "at_") {
		t.Fatalf("token prefix unexpected: %q", issued.Token)
	}
	tp, err := auth.AuthenticateBearerToken(ctx, issued.Token)
	if err != nil || tp.Scope != domain.ScopeReadOnly || tp.CanWrite() {
		t.Fatalf("AuthenticateBearerToken() = (%+v, %v)", tp, err)
	}

	// API token cannot create another API token.
	if _, err := auth.CreateAPIToken(ctx, tp, "escalate", domain.ScopeReadWrite); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("CreateAPIToken via bearer err = %v, want ErrForbidden", err)
	}

	// Revoke token and confirm it stops working.
	if err := auth.RevokeAPIToken(ctx, sess2.Principal, issued.Info.ID); err != nil {
		t.Fatalf("RevokeAPIToken() error = %v", err)
	}
	if _, err := auth.AuthenticateBearerToken(ctx, issued.Token); !errors.Is(err, domain.ErrUnauthorized) {
		t.Fatalf("revoked token err = %v, want ErrUnauthorized", err)
	}
}

func TestSettingsEncryptsProxyURLInSQLite(t *testing.T) {
	t.Parallel()
	ctx := context.Background()
	st := openCoreTestStore(t)

	box, err := crypto.NewBox("test-anitrace-secret-key-0123456789")
	if err != nil {
		t.Fatalf("NewBox() error = %v", err)
	}
	settings := core.NewSettingsService(st, box)
	adminPrincipal := domain.Principal{Kind: "session", UserID: "adm_1", Username: "admin", Scope: domain.ScopeReadWrite}
	tokenPrincipal := domain.Principal{Kind: "api_token", TokenID: "tok_1", Scope: domain.ScopeReadWrite}

	proxyURL := "socks5://alice:s3cr3t@proxy.example.com:1080"
	showRating := true
	useBgm := true

	// Bearer token cannot update settings.
	if _, err := settings.UpdateSettings(ctx, tokenPrincipal, core.UpdateSettingsInput{
		ProxyURL: &proxyURL,
	}); !errors.Is(err, domain.ErrForbidden) {
		t.Fatalf("UpdateSettings via bearer err = %v, want ErrForbidden", err)
	}

	got, err := settings.UpdateSettings(ctx, adminPrincipal, core.UpdateSettingsInput{
		ShowBangumiRating: &showRating,
		ProxyURL:          &proxyURL,
		UseForBangumi:     &useBgm,
	})
	if err != nil {
		t.Fatalf("UpdateSettings() error = %v", err)
	}
	if !got.ShowBangumiRating || !got.HasProxyURL || !got.Proxy.UseForBangumi {
		t.Fatalf("unexpected settings response: %+v", got)
	}
	if strings.Contains(got.Proxy.URL, "s3cr3t") {
		t.Fatalf("GetSettings leaked proxy password: %q", got.Proxy.URL)
	}

	// Verify raw SQLite column does NOT contain plaintext proxy URL or credentials (A01).
	rawRow, err := st.Reader().GetSetting(ctx, "outbound_proxy")
	if err != nil {
		t.Fatalf("GetSetting(outbound_proxy) error = %v", err)
	}
	if strings.Contains(rawRow.ValueJson, "proxy.example.com") || strings.Contains(rawRow.ValueJson, "s3cr3t") {
		t.Fatalf("SQLite stored plaintext proxy URL: %s", rawRow.ValueJson)
	}

	// Internal decrypted config matches original.
	decrypted, err := settings.GetDecryptedProxyConfig(ctx)
	if err != nil {
		t.Fatalf("GetDecryptedProxyConfig() error = %v", err)
	}
	if decrypted.URL != proxyURL || !decrypted.UseForBangumi {
		t.Fatalf("decrypted config = %+v, want URL %q", decrypted, proxyURL)
	}
}
