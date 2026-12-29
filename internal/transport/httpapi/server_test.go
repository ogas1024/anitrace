package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/transport/httpapi"
)

func newTestServer(t *testing.T) (*httpapi.Server, *store.Store) {
	t.Helper()
	st, err := store.Open(context.Background(), filepath.Join(t.TempDir(), "httpapi.db"))
	if err != nil {
		t.Fatalf("store.Open() error = %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })

	box, err := crypto.NewBox("httpapi-test-secret-key-0123456789")
	if err != nil {
		t.Fatalf("crypto.NewBox() error = %v", err)
	}
	authSvc := core.NewAuthService(st, core.AuthOptions{})
	settingsSvc := core.NewSettingsService(st, box)

	srv := httpapi.New(httpapi.Dependencies{
		Health:   st,
		Auth:     authSvc,
		Settings: settingsSvc,
	}, httpapi.Config{Version: "0.7.0-test"})
	return srv, st
}

func TestA01SecurityAndSettingsFlow(t *testing.T) {
	t.Parallel()
	srv, st := newTestServer(t)
	h := srv.Handler()

	// 1. /healthz is publicly accessible and returns 200.
	ctx := context.Background()
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequestWithContext(ctx, http.MethodGet, "/healthz", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /healthz = %d, want 200", rec.Code)
	}

	// 2. Unauthenticated access to protected APIs returns 401 (A01).
	for _, tc := range []struct {
		method string
		path   string
	}{
		{http.MethodGet, "/api/v1/settings"},
		{http.MethodPut, "/api/v1/settings"},
		{http.MethodGet, "/api/v1/auth/tokens"},
		{http.MethodPost, "/api/v1/auth/tokens"},
	} {
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequestWithContext(ctx, tc.method, tc.path, nil))
		if rec.Code != http.StatusUnauthorized {
			t.Fatalf("%s %s without auth = %d, want 401", tc.method, tc.path, rec.Code)
		}
	}

	// 3. Setup single admin and receive HttpOnly session cookie.
	setupBody := `{"username":"admin","password":"strong-password-123"}`
	rec = httptest.NewRecorder()
	req := httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/auth/setup", strings.NewReader(setupBody))
	req.Header.Set("Content-Type", "application/json")
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("POST /api/v1/auth/setup = %d (%s), want 200", rec.Code, rec.Body.String())
	}
	cookies := rec.Result().Cookies()
	if len(cookies) == 0 || !cookies[0].HttpOnly {
		t.Fatalf("expected HttpOnly session cookie, got %+v", cookies)
	}
	sessionCookie := cookies[0]

	// 4. Update settings with encrypted proxy URL via admin session.
	putBody := `{"show_bangumi_rating":true,"proxy":{"url":"http://u:p@proxy.example.com:8080","use_for_bangumi":true}}`
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/settings", strings.NewReader(putBody))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("PUT /api/v1/settings = %d (%s), want 200", rec.Code, rec.Body.String())
	}
	if strings.Contains(rec.Body.String(), "u:p@") {
		t.Fatalf("settings response leaked proxy credentials: %s", rec.Body.String())
	}

	// Confirm raw DB does not store plaintext proxy URL.
	rawRow, err := st.Reader().GetSetting(context.Background(), "outbound_proxy")
	if err != nil {
		t.Fatalf("GetSetting() error = %v", err)
	}
	if strings.Contains(rawRow.ValueJson, "proxy.example.com") {
		t.Fatalf("plaintext proxy URL persisted in SQLite: %s", rawRow.ValueJson)
	}

	// 5. Issue a read_only API token, verify it can read settings but cannot mutate settings.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPost, "/api/v1/auth/tokens", strings.NewReader(`{"name":"mcp-ro","scope":"read_only"}`))
	req.Header.Set("Content-Type", "application/json")
	req.AddCookie(sessionCookie)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("POST /api/v1/auth/tokens = %d (%s), want 200", rec.Code, rec.Body.String())
	}
	var issued struct {
		Token string `json:"token"`
		Info  struct {
			ID string `json:"id"`
		} `json:"info"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &issued); err != nil {
		t.Fatalf("unmarshal token response: %v", err)
	}

	// GET /api/v1/settings with Bearer token succeeds.
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/settings", nil)
	req.Header.Set("Authorization", "Bearer "+issued.Token)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /api/v1/settings with bearer = %d, want 200", rec.Code)
	}

	// PUT /api/v1/settings with Bearer token is forbidden (403).
	rec = httptest.NewRecorder()
	req = httptest.NewRequestWithContext(ctx, http.MethodPut, "/api/v1/settings", bytes.NewBufferString(`{"show_bangumi_rating":false}`))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+issued.Token)
	h.ServeHTTP(rec, req)
	if rec.Code != http.StatusForbidden {
		t.Fatalf("PUT /api/v1/settings with bearer = %d, want 403", rec.Code)
	}

	// 6. Export OpenAPI 3.1 document succeeds and contains expected paths.
	specBytes, err := srv.OpenAPIJSON()
	if err != nil {
		t.Fatalf("OpenAPIJSON() error = %v", err)
	}
	if !strings.Contains(string(specBytes), "/api/v1/settings") {
		t.Fatal("exported OpenAPI JSON missing /api/v1/settings")
	}
}
