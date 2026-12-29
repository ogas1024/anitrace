package httpapi

import (
	"context"
	"encoding/json"
	"errors"
	"io/fs"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/danielgtaylor/huma/v2"
	"github.com/danielgtaylor/huma/v2/adapters/humachi"
	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"

	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/transport/httpapi/webdist"
	mcpserver "github.com/ogas1024/anitrace/internal/transport/mcp"
)

const sessionCookieName = "anitrace_session"

// HealthChecker abstracts readiness checks for /healthz.
type HealthChecker interface {
	Ping(ctx context.Context) error
}

// Config configures the HTTP API server.
type Config struct {
	Version      string
	SecureCookie bool
	TrustProxy   bool
	WebFS        fs.FS
}

// Dependencies holds the core services wired into the HTTP transport.
type Dependencies struct {
	Health     HealthChecker
	Auth       *core.AuthService
	Settings   *core.SettingsService
	Library    *core.LibraryService
	Footprints *core.FootprintService
	Resources  *core.ResourceService
	Emby       *core.EmbyService
	Backup     *core.BackupService
}

// Server wraps the Chi router and Huma OpenAPI 3.1 API instance.
type Server struct {
	router chi.Router
	api    huma.API
	deps   Dependencies
	cfg    Config
}

type principalCtxKey struct{}

// New constructs the HTTP server and registers all OpenAPI 3.1 endpoints.
// Dependencies may be zero-valued when only exporting the OpenAPI schema.
func New(deps Dependencies, cfg Config) *Server {
	if cfg.Version == "" {
		cfg.Version = "0.7.0-dev"
	}

	r := chi.NewRouter()
	r.Use(middleware.Recoverer)
	r.Use(middleware.RequestID)

	humaCfg := huma.DefaultConfig("AniTrace API", cfg.Version)
	humaCfg.Info.Description = "Personal Bangumi tracking frontend & Emby library companion API."
	humaCfg.Components.SecuritySchemes = map[string]*huma.SecurityScheme{
		"bearerAuth": {
			Type:         "http",
			Scheme:       "bearer",
			BearerFormat: "API Token",
		},
		"sessionCookie": {
			Type: "apiKey",
			In:   "cookie",
			Name: sessionCookieName,
		},
	}

	api := humachi.New(r, humaCfg)
	s := &Server{
		router: r,
		api:    api,
		deps:   deps,
		cfg:    cfg,
	}

	s.registerRoutes()
	return s
}

// Handler returns the http.Handler for serving requests.
func (s *Server) Handler() http.Handler {
	return s.router
}

// OpenAPIJSON renders the canonical indented OpenAPI 3.1 JSON document.
func (s *Server) OpenAPIJSON() ([]byte, error) {
	raw, err := json.MarshalIndent(s.api.OpenAPI(), "", "  ")
	if err != nil {
		return nil, err
	}
	return append(raw, '\n'), nil
}

func (s *Server) registerRoutes() {
	s.router.Get("/healthz", s.handleHealthz)

	// Unauthenticated auth status / setup / login routes.
	huma.Register(s.api, huma.Operation{
		OperationID: "get-auth-status",
		Method:      http.MethodGet,
		Path:        "/api/v1/auth/status",
		Summary:     "Check initialization and authentication status",
		Tags:        []string{"Auth"},
	}, s.handleAuthStatus)

	huma.Register(s.api, huma.Operation{
		OperationID: "setup-admin",
		Method:      http.MethodPost,
		Path:        "/api/v1/auth/setup",
		Summary:     "Initialize the single admin account",
		Tags:        []string{"Auth"},
	}, s.handleSetupAdmin)

	huma.Register(s.api, huma.Operation{
		OperationID: "login",
		Method:      http.MethodPost,
		Path:        "/api/v1/auth/login",
		Summary:     "Sign in with admin credentials",
		Tags:        []string{"Auth"},
	}, s.handleLogin)

	// Authenticated routes.
	authSecurity := []map[string][]string{
		{"sessionCookie": {}},
		{"bearerAuth": {}},
	}
	sessionSecurity := []map[string][]string{
		{"sessionCookie": {}},
	}

	authedGroup := huma.NewGroup(s.api)
	authedGroup.UseMiddleware(s.requireAuthMiddleware)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "logout",
		Method:      http.MethodPost,
		Path:        "/api/v1/auth/logout",
		Summary:     "Sign out current session",
		Tags:        []string{"Auth"},
		Security:    sessionSecurity,
	}, s.handleLogout)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "change-password",
		Method:      http.MethodPost,
		Path:        "/api/v1/auth/password",
		Summary:     "Change admin password",
		Tags:        []string{"Auth"},
		Security:    sessionSecurity,
	}, s.handleChangePassword)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-api-tokens",
		Method:      http.MethodGet,
		Path:        "/api/v1/auth/tokens",
		Summary:     "List issued API tokens",
		Tags:        []string{"Auth"},
		Security:    sessionSecurity,
	}, s.handleListAPITokens)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "create-api-token",
		Method:      http.MethodPost,
		Path:        "/api/v1/auth/tokens",
		Summary:     "Create a scoped Bearer API token",
		Tags:        []string{"Auth"},
		Security:    sessionSecurity,
	}, s.handleCreateAPIToken)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "revoke-api-token",
		Method:      http.MethodDelete,
		Path:        "/api/v1/auth/tokens/{id}",
		Summary:     "Revoke an API token",
		Tags:        []string{"Auth"},
		Security:    sessionSecurity,
	}, s.handleRevokeAPIToken)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "get-settings",
		Method:      http.MethodGet,
		Path:        "/api/v1/settings",
		Summary:     "Get application preferences and masked outbound proxy settings",
		Tags:        []string{"Settings"},
		Security:    authSecurity,
	}, s.handleGetSettings)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "update-settings",
		Method:      http.MethodPut,
		Path:        "/api/v1/settings",
		Summary:     "Update preferences and encrypted outbound proxy settings",
		Tags:        []string{"Settings"},
		Security:    sessionSecurity,
	}, s.handleUpdateSettings)

	s.registerLibraryRoutes(authedGroup, authSecurity, sessionSecurity)
	s.registerFootprintRoutes(authedGroup, authSecurity)
	s.registerResourceRoutes(authedGroup, authSecurity)
	s.registerEmbyRoutes(authedGroup, authSecurity, sessionSecurity)
	s.registerBackupRoutes(authedGroup, authSecurity, sessionSecurity)

	// Official Go MCP SDK Streamable HTTP endpoint (authenticated via Bearer API token or session).
	mcpHandler := mcpserver.NewHTTPHandler(mcpserver.Dependencies{
		Library:    s.deps.Library,
		Footprints: s.deps.Footprints,
		Resources:  s.deps.Resources,
		Emby:       s.deps.Emby,
		Version:    s.cfg.Version,
	}, s.deps.Auth, mcpserver.HTTPOptions{
		TrustProxy: s.cfg.TrustProxy,
	})
	s.router.Handle("/mcp", mcpHandler)

	// Embedded React SPA fallback for all non-API/MCP routes.
	webFS := s.cfg.WebFS
	if webFS == nil {
		if embedded, err := webdist.FS(); err == nil {
			webFS = embedded
		}
	}
	if webFS != nil {
		s.router.NotFound(NewSPAHandler(webFS).ServeHTTP)
	}
}

func (s *Server) handleHealthz(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	if s.deps.Health != nil {
		if err := s.deps.Health.Ping(r.Context()); err != nil {
			w.WriteHeader(http.StatusServiceUnavailable)
			_, _ = w.Write([]byte(`{"status":"unhealthy"}`))
			return
		}
	}
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte(`{"status":"ok"}`))
}

func (s *Server) requireAuthMiddleware(ctx huma.Context, next func(huma.Context)) {
	principal, viaSession, err := s.authenticateHumaContext(ctx)
	if err != nil {
		_ = huma.WriteErr(s.api, ctx, http.StatusUnauthorized, "authentication required")
		return
	}

	if viaSession && isStateChangingMethod(ctx.Method()) {
		if !s.isSameOrigin(ctx) {
			_ = huma.WriteErr(s.api, ctx, http.StatusForbidden, "cross-origin state-changing request rejected")
			return
		}
	}

	next(huma.WithValue(ctx, principalCtxKey{}, principal))
}

func (s *Server) authenticateHumaContext(ctx huma.Context) (domain.Principal, bool, error) {
	if s.deps.Auth == nil {
		return domain.Principal{}, false, domain.ErrUnauthorized
	}

	authHeader := strings.TrimSpace(ctx.Header("Authorization"))
	if strings.HasPrefix(strings.ToLower(authHeader), "bearer ") {
		rawToken := strings.TrimSpace(authHeader[7:])
		p, err := s.deps.Auth.AuthenticateBearerToken(ctx.Context(), rawToken)
		return p, false, err
	}

	cookieToken := extractCookieValue(ctx.Header("Cookie"), sessionCookieName)
	if cookieToken != "" {
		p, err := s.deps.Auth.AuthenticateSession(ctx.Context(), cookieToken)
		return p, true, err
	}

	return domain.Principal{}, false, domain.ErrUnauthorized
}

func (s *Server) isSameOrigin(ctx huma.Context) bool {
	origin := strings.TrimSpace(ctx.Header("Origin"))
	if origin == "" {
		return true
	}
	u, err := url.Parse(origin)
	if err != nil || u.Host == "" {
		return false
	}
	return strings.EqualFold(u.Host, ctx.Host())
}

func isStateChangingMethod(method string) bool {
	switch method {
	case http.MethodPost, http.MethodPut, http.MethodPatch, http.MethodDelete:
		return true
	default:
		return false
	}
}

func principalFromContext(ctx context.Context) (domain.Principal, bool) {
	p, ok := ctx.Value(principalCtxKey{}).(domain.Principal)
	return p, ok
}

func extractCookieValue(cookieHeader, name string) string {
	for _, part := range strings.Split(cookieHeader, ";") {
		k, v, ok := strings.Cut(strings.TrimSpace(part), "=")
		if ok && k == name {
			return strings.TrimSpace(v)
		}
	}
	return ""
}

func (s *Server) buildSessionCookie(token string, expiresAt time.Time) string {
	c := &http.Cookie{
		Name:     sessionCookieName,
		Value:    token,
		Path:     "/",
		Expires:  expiresAt.UTC(),
		HttpOnly: true,
		SameSite: http.SameSiteLaxMode,
		Secure:   s.cfg.SecureCookie,
	}
	return c.String()
}

func (s *Server) buildClearSessionCookie() string {
	c := &http.Cookie{
		Name:     sessionCookieName,
		Value:    "",
		Path:     "/",
		MaxAge:   -1,
		Expires:  time.Unix(0, 0).UTC(),
		HttpOnly: true,
		SameSite: http.SameSiteLaxMode,
		Secure:   s.cfg.SecureCookie,
	}
	return c.String()
}

func mapDomainError(err error) error {
	switch {
	case errors.Is(err, domain.ErrUnauthorized):
		return huma.Error401Unauthorized(err.Error())
	case errors.Is(err, domain.ErrForbidden):
		return huma.Error403Forbidden(err.Error())
	case errors.Is(err, domain.ErrNotFound):
		return huma.Error404NotFound(err.Error())
	case errors.Is(err, domain.ErrAlreadySetup), errors.Is(err, domain.ErrConflict), errors.Is(err, domain.ErrBangumiAuthPaused):
		return huma.Error409Conflict(err.Error())
	case errors.Is(err, domain.ErrRateLimited):
		return huma.Error429TooManyRequests(err.Error())
	case errors.Is(err, domain.ErrValidation), errors.Is(err, domain.ErrSourceUnsupported):
		return huma.Error422UnprocessableEntity(err.Error())
	case errors.Is(err, domain.ErrInvalidArgument), errors.Is(err, domain.ErrNotInitialized), errors.Is(err, domain.ErrUnsafeURL), errors.Is(err, domain.ErrBangumiNotConfigured), errors.Is(err, domain.ErrEmbyNotConfigured), errors.Is(err, domain.ErrTMDBNotConfigured):
		return huma.Error400BadRequest(err.Error())
	case errors.Is(err, domain.ErrUpstream), errors.Is(err, domain.ErrSourceUnavailable):
		return huma.Error502BadGateway(err.Error())
	default:
		return huma.Error500InternalServerError("internal server error")
	}
}

// --- DTOs & Handlers ---

type PrincipalDTO struct {
	Kind      string `json:"kind"`
	Username  string `json:"username,omitempty"`
	TokenID   string `json:"token_id,omitempty"`
	TokenName string `json:"token_name,omitempty"`
	Scope     string `json:"scope"`
}

func toPrincipalDTO(p domain.Principal) *PrincipalDTO {
	return &PrincipalDTO{
		Kind:      p.Kind,
		Username:  p.Username,
		TokenID:   p.TokenID,
		TokenName: p.TokenName,
		Scope:     string(p.Scope),
	}
}

type AuthStatusInput struct {
	Authorization string `header:"Authorization"`
	Cookie        string `header:"Cookie"`
}

type AuthStatusOutput struct {
	Body struct {
		Initialized   bool          `json:"initialized"`
		Authenticated bool          `json:"authenticated"`
		Principal     *PrincipalDTO `json:"principal,omitempty"`
	}
}

func (s *Server) handleAuthStatus(ctx context.Context, in *AuthStatusInput) (*AuthStatusOutput, error) {
	initialized, err := s.deps.Auth.IsInitialized(ctx)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &AuthStatusOutput{}
	out.Body.Initialized = initialized

	if strings.HasPrefix(strings.ToLower(strings.TrimSpace(in.Authorization)), "bearer ") {
		raw := strings.TrimSpace(in.Authorization[7:])
		if p, err := s.deps.Auth.AuthenticateBearerToken(ctx, raw); err == nil {
			out.Body.Authenticated = true
			out.Body.Principal = toPrincipalDTO(p)
			return out, nil
		}
	}
	if cookieTok := extractCookieValue(in.Cookie, sessionCookieName); cookieTok != "" {
		if p, err := s.deps.Auth.AuthenticateSession(ctx, cookieTok); err == nil {
			out.Body.Authenticated = true
			out.Body.Principal = toPrincipalDTO(p)
		}
	}
	return out, nil
}

type SetupAdminInput struct {
	Body struct {
		Username string `json:"username" minLength:"2" maxLength:"64"`
		Password string `json:"password" minLength:"8" maxLength:"128"`
	}
}

type SessionOutput struct {
	SetCookie string `header:"Set-Cookie"`
	Body      struct {
		Principal *PrincipalDTO `json:"principal"`
	}
}

func (s *Server) handleSetupAdmin(ctx context.Context, in *SetupAdminInput) (*SessionOutput, error) {
	res, err := s.deps.Auth.SetupAdmin(ctx, in.Body.Username, in.Body.Password)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &SessionOutput{
		SetCookie: s.buildSessionCookie(res.Token, res.ExpiresAt),
	}
	out.Body.Principal = toPrincipalDTO(res.Principal)
	return out, nil
}

type LoginInput struct {
	XForwardedFor string `header:"X-Forwarded-For"`
	XRealIP       string `header:"X-Real-IP"`
	Body          struct {
		Username string `json:"username" minLength:"1" maxLength:"64"`
		Password string `json:"password" minLength:"1" maxLength:"128"`
	}
}

func (s *Server) handleLogin(ctx context.Context, in *LoginInput) (*SessionOutput, error) {
	clientKey := "local"
	if s.cfg.TrustProxy {
		if xff := strings.TrimSpace(in.XForwardedFor); xff != "" {
			clientKey = strings.TrimSpace(strings.Split(xff, ",")[0])
		} else if xri := strings.TrimSpace(in.XRealIP); xri != "" {
			clientKey = xri
		}
	}
	if host, _, err := net.SplitHostPort(clientKey); err == nil {
		clientKey = host
	}

	res, err := s.deps.Auth.Login(ctx, clientKey, in.Body.Username, in.Body.Password)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &SessionOutput{
		SetCookie: s.buildSessionCookie(res.Token, res.ExpiresAt),
	}
	out.Body.Principal = toPrincipalDTO(res.Principal)
	return out, nil
}

type LogoutInput struct {
	Cookie string `header:"Cookie"`
}

type LogoutOutput struct {
	SetCookie string `header:"Set-Cookie"`
	Body      struct {
		OK bool `json:"ok"`
	}
}

func (s *Server) handleLogout(ctx context.Context, in *LogoutInput) (*LogoutOutput, error) {
	if cookieTok := extractCookieValue(in.Cookie, sessionCookieName); cookieTok != "" {
		_ = s.deps.Auth.Logout(ctx, cookieTok)
	}
	out := &LogoutOutput{
		SetCookie: s.buildClearSessionCookie(),
	}
	out.Body.OK = true
	return out, nil
}

type ChangePasswordInput struct {
	Body struct {
		CurrentPassword string `json:"current_password" minLength:"1" maxLength:"128"`
		NewPassword     string `json:"new_password" minLength:"8" maxLength:"128"`
	}
}

type ChangePasswordOutput struct {
	SetCookie string `header:"Set-Cookie"`
	Body      struct {
		OK bool `json:"ok"`
	}
}

func (s *Server) handleChangePassword(ctx context.Context, in *ChangePasswordInput) (*ChangePasswordOutput, error) {
	principal, _ := principalFromContext(ctx)
	if err := s.deps.Auth.ChangePassword(ctx, principal, in.Body.CurrentPassword, in.Body.NewPassword); err != nil {
		return nil, mapDomainError(err)
	}
	out := &ChangePasswordOutput{
		SetCookie: s.buildClearSessionCookie(),
	}
	out.Body.OK = true
	return out, nil
}

type ListAPITokensOutput struct {
	Body struct {
		Tokens []domain.APITokenInfo `json:"tokens"`
	}
}

func (s *Server) handleListAPITokens(ctx context.Context, _ *struct{}) (*ListAPITokensOutput, error) {
	principal, _ := principalFromContext(ctx)
	tokens, err := s.deps.Auth.ListAPITokens(ctx, principal)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &ListAPITokensOutput{}
	out.Body.Tokens = tokens
	return out, nil
}

type CreateAPITokenInput struct {
	Body struct {
		Name  string `json:"name" minLength:"1" maxLength:"80"`
		Scope string `json:"scope" enum:"read_only,read_write"`
	}
}

type CreateAPITokenOutput struct {
	Body core.IssuedAPIToken
}

func (s *Server) handleCreateAPIToken(ctx context.Context, in *CreateAPITokenInput) (*CreateAPITokenOutput, error) {
	principal, _ := principalFromContext(ctx)
	issued, err := s.deps.Auth.CreateAPIToken(ctx, principal, in.Body.Name, domain.TokenScope(in.Body.Scope))
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &CreateAPITokenOutput{Body: issued}, nil
}

type RevokeAPITokenInput struct {
	ID string `path:"id"`
}

type RevokeAPITokenOutput struct {
	Body struct {
		OK bool `json:"ok"`
	}
}

func (s *Server) handleRevokeAPIToken(ctx context.Context, in *RevokeAPITokenInput) (*RevokeAPITokenOutput, error) {
	principal, _ := principalFromContext(ctx)
	if err := s.deps.Auth.RevokeAPIToken(ctx, principal, in.ID); err != nil {
		return nil, mapDomainError(err)
	}
	out := &RevokeAPITokenOutput{}
	out.Body.OK = true
	return out, nil
}

type SettingsOutput struct {
	Body domain.AppSettings
}

func (s *Server) handleGetSettings(ctx context.Context, _ *struct{}) (*SettingsOutput, error) {
	settings, err := s.deps.Settings.GetSettings(ctx)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &SettingsOutput{Body: settings}, nil
}

type UpdateSettingsInput struct {
	Body struct {
		ShowBangumiRating *bool `json:"show_bangumi_rating,omitempty"`
		Proxy             *struct {
			URL           *string `json:"url,omitempty"`
			UseForBangumi *bool   `json:"use_for_bangumi,omitempty"`
			UseForScraper *bool   `json:"use_for_scraper,omitempty"`
			UseForTMDB    *bool   `json:"use_for_tmdb,omitempty"`
		} `json:"proxy,omitempty"`
	}
}

func (s *Server) handleUpdateSettings(ctx context.Context, in *UpdateSettingsInput) (*SettingsOutput, error) {
	principal, _ := principalFromContext(ctx)
	upd := core.UpdateSettingsInput{
		ShowBangumiRating: in.Body.ShowBangumiRating,
	}
	if in.Body.Proxy != nil {
		upd.ProxyURL = in.Body.Proxy.URL
		upd.UseForBangumi = in.Body.Proxy.UseForBangumi
		upd.UseForScraper = in.Body.Proxy.UseForScraper
		upd.UseForTMDB = in.Body.Proxy.UseForTMDB
	}
	settings, err := s.deps.Settings.UpdateSettings(ctx, principal, upd)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &SettingsOutput{Body: settings}, nil
}
