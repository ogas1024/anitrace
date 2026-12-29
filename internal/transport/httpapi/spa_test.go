package httpapi_test

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/fstest"

	"github.com/ogas1024/anitrace/internal/transport/httpapi"
)

func TestEmbeddedSPAServingAndFallback(t *testing.T) {
	t.Parallel()

	mockFS := fstest.MapFS{
		"index.html": {
			Data: []byte("<!doctype html><html><body><div id=\"root\">anitrace</div></body></html>"),
		},
		"assets/app-abc123.js": {
			Data: []byte("console.log('anitrace');"),
		},
		"favicon.png": {
			Data: []byte("PNG"),
		},
	}

	srv := httpapi.New(httpapi.Dependencies{}, httpapi.Config{
		Version: "0.7.0-test",
		WebFS:   mockFS,
	})
	h := srv.Handler()
	ctx := context.Background()

	// Root & client-side SPA routes serve index.html with no-cache.
	for _, route := range []string{"/", "/library/watching", "/history", "/works/wrk_123", "/settings"} {
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequestWithContext(ctx, http.MethodGet, route, nil))
		if rec.Code != http.StatusOK {
			t.Fatalf("GET %s = %d, want 200", route, rec.Code)
		}
		if !strings.Contains(rec.Header().Get("Content-Type"), "text/html") {
			t.Fatalf("GET %s Content-Type = %q, want text/html", route, rec.Header().Get("Content-Type"))
		}
		if rec.Header().Get("Cache-Control") != "no-cache" {
			t.Fatalf("GET %s Cache-Control = %q, want no-cache", route, rec.Header().Get("Cache-Control"))
		}
		if !strings.Contains(rec.Body.String(), "anitrace") {
			t.Fatalf("GET %s body missing SPA marker", route)
		}
	}

	// Hashed static assets serve directly with immutable cache header.
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequestWithContext(ctx, http.MethodGet, "/assets/app-abc123.js", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /assets/app-abc123.js = %d, want 200", rec.Code)
	}
	if !strings.Contains(rec.Header().Get("Cache-Control"), "immutable") {
		t.Fatalf("asset Cache-Control = %q, want immutable", rec.Header().Get("Cache-Control"))
	}

	// Unknown /api/v1/* endpoints return 404 JSON, never index.html.
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequestWithContext(ctx, http.MethodGet, "/api/v1/does-not-exist", nil))
	if rec.Code != http.StatusNotFound {
		t.Fatalf("GET /api/v1/does-not-exist = %d, want 404", rec.Code)
	}
	if !strings.Contains(rec.Header().Get("Content-Type"), "application/json") {
		t.Fatalf("unknown API Content-Type = %q, want application/json", rec.Header().Get("Content-Type"))
	}
}

func TestMissingEmbeddedWebBundleReturns503(t *testing.T) {
	t.Parallel()

	srv := httpapi.New(httpapi.Dependencies{}, httpapi.Config{
		Version: "0.7.0-test",
		WebFS:   fstest.MapFS{},
	})
	rec := httptest.NewRecorder()
	srv.Handler().ServeHTTP(rec, httptest.NewRequestWithContext(context.Background(), http.MethodGet, "/", nil))
	if rec.Code != http.StatusServiceUnavailable {
		t.Fatalf("GET / without embedded index.html = %d, want 503", rec.Code)
	}
}
