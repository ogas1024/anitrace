package core

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"strings"
	"sync"
	"time"

	"golang.org/x/crypto/argon2"

	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

const (
	argonTime    uint32 = 2
	argonMemory  uint32 = 64 * 1024
	argonThreads uint8  = 4
	argonKeyLen  uint32 = 32
	argonSaltLen        = 16

	defaultSessionTTL   = 30 * 24 * time.Hour
	defaultRateWindow   = 15 * time.Minute
	defaultMaxLoginFail = 10
)

// AuthOptions configures optional overrides for AuthService.
type AuthOptions struct {
	SessionTTL   time.Duration
	RateWindow   time.Duration
	MaxLoginFail int
	Now          func() time.Time
}

// AuthService manages single-admin authentication, login rate limiting,
// HttpOnly sessions, and revocable scoped Bearer API tokens.
type AuthService struct {
	store        *store.Store
	sessionTTL   time.Duration
	rateWindow   time.Duration
	maxLoginFail int
	now          func() time.Time

	rateMu       sync.Mutex
	failedLogins map[string][]time.Time
}

// NewAuthService constructs an AuthService.
func NewAuthService(st *store.Store, opts AuthOptions) *AuthService {
	ttl := opts.SessionTTL
	if ttl <= 0 {
		ttl = defaultSessionTTL
	}
	win := opts.RateWindow
	if win <= 0 {
		win = defaultRateWindow
	}
	maxFail := opts.MaxLoginFail
	if maxFail <= 0 {
		maxFail = defaultMaxLoginFail
	}
	nowFn := opts.Now
	if nowFn == nil {
		nowFn = func() time.Time { return time.Now().UTC() }
	}
	return &AuthService{
		store:        st,
		sessionTTL:   ttl,
		rateWindow:   win,
		maxLoginFail: maxFail,
		now:          nowFn,
		failedLogins: make(map[string][]time.Time),
	}
}

// IsInitialized reports whether the single admin account has been created.
func (s *AuthService) IsInitialized(ctx context.Context) (bool, error) {
	count, err := s.store.Reader().CountAdminUsers(ctx)
	if err != nil {
		return false, fmt.Errorf("count admin users: %w", err)
	}
	return count > 0, nil
}

// SessionResult holds a newly issued raw session token and principal metadata.
type SessionResult struct {
	Token     string
	ExpiresAt time.Time
	Principal domain.Principal
}

// SetupAdmin creates the single admin account when none exists yet and starts a session.
func (s *AuthService) SetupAdmin(ctx context.Context, username, password string) (SessionResult, error) {
	username = strings.TrimSpace(username)
	if len(username) < 2 || len(username) > 64 {
		return SessionResult{}, fmt.Errorf("%w: username must be 2-64 characters", domain.ErrInvalidArgument)
	}
	if len(password) < 8 || len(password) > 128 {
		return SessionResult{}, fmt.Errorf("%w: password must be 8-128 characters", domain.ErrInvalidArgument)
	}

	hash, err := hashPassword(password)
	if err != nil {
		return SessionResult{}, err
	}

	now := s.now().UTC()
	nowStr := now.Format(time.RFC3339Nano)
	rawToken, tokenHash, err := generateOpaqueToken("")
	if err != nil {
		return SessionResult{}, err
	}
	expiresAt := now.Add(s.sessionTTL)
	adminID := domain.NewID(domain.PrefixAdmin)

	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		count, err := q.CountAdminUsers(ctx)
		if err != nil {
			return fmt.Errorf("count admin users: %w", err)
		}
		if count > 0 {
			return domain.ErrAlreadySetup
		}
		if _, err := q.CreateAdminUser(ctx, sqlcgen.CreateAdminUserParams{
			ID:           adminID,
			Username:     username,
			PasswordHash: hash,
			CreatedAt:    nowStr,
			UpdatedAt:    nowStr,
		}); err != nil {
			return fmt.Errorf("create admin user: %w", err)
		}
		if err := q.CreateSession(ctx, sqlcgen.CreateSessionParams{
			ID:        tokenHash,
			UserID:    adminID,
			ExpiresAt: expiresAt.Format(time.RFC3339Nano),
			CreatedAt: nowStr,
		}); err != nil {
			return fmt.Errorf("create initial session: %w", err)
		}
		return nil
	})
	if err != nil {
		return SessionResult{}, err
	}

	return SessionResult{
		Token:     rawToken,
		ExpiresAt: expiresAt,
		Principal: domain.Principal{
			Kind:     "session",
			UserID:   adminID,
			Username: username,
			Scope:    domain.ScopeReadWrite,
		},
	}, nil
}

// Login validates credentials with per-client rate limiting and creates a new session.
func (s *AuthService) Login(ctx context.Context, clientKey, username, password string) (SessionResult, error) {
	if s.isRateLimited(clientKey) {
		return SessionResult{}, domain.ErrRateLimited
	}

	initialized, err := s.IsInitialized(ctx)
	if err != nil {
		return SessionResult{}, err
	}
	if !initialized {
		return SessionResult{}, domain.ErrNotInitialized
	}

	user, err := s.store.Reader().GetAdminUserByUsername(ctx, strings.TrimSpace(username))
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			s.recordLoginFailure(clientKey)
			return SessionResult{}, domain.ErrUnauthorized
		}
		return SessionResult{}, fmt.Errorf("lookup admin user: %w", err)
	}

	ok, err := verifyPassword(password, user.PasswordHash)
	if err != nil || !ok {
		s.recordLoginFailure(clientKey)
		return SessionResult{}, domain.ErrUnauthorized
	}

	s.clearLoginFailures(clientKey)

	now := s.now().UTC()
	rawToken, tokenHash, err := generateOpaqueToken("")
	if err != nil {
		return SessionResult{}, err
	}
	expiresAt := now.Add(s.sessionTTL)

	if err := s.store.Writer().CreateSession(ctx, sqlcgen.CreateSessionParams{
		ID:        tokenHash,
		UserID:    user.ID,
		ExpiresAt: expiresAt.Format(time.RFC3339Nano),
		CreatedAt: now.Format(time.RFC3339Nano),
	}); err != nil {
		return SessionResult{}, fmt.Errorf("create session: %w", err)
	}

	return SessionResult{
		Token:     rawToken,
		ExpiresAt: expiresAt,
		Principal: domain.Principal{
			Kind:     "session",
			UserID:   user.ID,
			Username: user.Username,
			Scope:    domain.ScopeReadWrite,
		},
	}, nil
}

// AuthenticateSession verifies a raw session cookie token and returns the authenticated principal.
func (s *AuthService) AuthenticateSession(ctx context.Context, rawToken string) (domain.Principal, error) {
	if strings.TrimSpace(rawToken) == "" {
		return domain.Principal{}, domain.ErrUnauthorized
	}
	row, err := s.store.Reader().GetSessionWithUser(ctx, sha256Hex(rawToken))
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.Principal{}, domain.ErrUnauthorized
		}
		return domain.Principal{}, fmt.Errorf("get session: %w", err)
	}
	expiresAt, err := time.Parse(time.RFC3339Nano, row.ExpiresAt)
	if err != nil || !expiresAt.After(s.now().UTC()) {
		_ = s.store.Writer().DeleteSession(ctx, row.SessionID)
		return domain.Principal{}, domain.ErrUnauthorized
	}
	return domain.Principal{
		Kind:     "session",
		UserID:   row.UserID,
		Username: row.Username,
		Scope:    domain.ScopeReadWrite,
	}, nil
}

// Logout invalidates the session associated with rawToken.
func (s *AuthService) Logout(ctx context.Context, rawToken string) error {
	if strings.TrimSpace(rawToken) == "" {
		return nil
	}
	return s.store.Writer().DeleteSession(ctx, sha256Hex(rawToken))
}

// ChangePassword updates the admin password and revokes existing sessions.
func (s *AuthService) ChangePassword(ctx context.Context, principal domain.Principal, currentPassword, newPassword string) error {
	if !principal.IsSession() {
		return domain.ErrForbidden
	}
	if len(newPassword) < 8 || len(newPassword) > 128 {
		return fmt.Errorf("%w: new password must be 8-128 characters", domain.ErrInvalidArgument)
	}
	user, err := s.store.Reader().GetAdminUserByID(ctx, principal.UserID)
	if err != nil {
		return fmt.Errorf("load admin user: %w", err)
	}
	ok, err := verifyPassword(currentPassword, user.PasswordHash)
	if err != nil || !ok {
		return domain.ErrUnauthorized
	}
	newHash, err := hashPassword(newPassword)
	if err != nil {
		return err
	}
	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	return s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		if err := q.UpdateAdminPassword(ctx, sqlcgen.UpdateAdminPasswordParams{
			PasswordHash: newHash,
			UpdatedAt:    nowStr,
			ID:           user.ID,
		}); err != nil {
			return err
		}
		return q.DeleteSessionsByUserID(ctx, user.ID)
	})
}

// AdminResetPassword resets the admin user's password directly against SQLite
// (for container-side ops commands) and revokes all existing web sessions.
// When username is empty, it resets the sole initialized admin account.
func (s *AuthService) AdminResetPassword(ctx context.Context, username, newPassword string) (string, error) {
	if len(newPassword) < 8 || len(newPassword) > 128 {
		return "", fmt.Errorf("%w: new password must be 8-128 characters", domain.ErrInvalidArgument)
	}

	var target sqlcgen.AdminUser
	username = strings.TrimSpace(username)
	if username != "" {
		user, err := s.store.Reader().GetAdminUserByUsername(ctx, username)
		if err != nil {
			if errors.Is(err, sql.ErrNoRows) {
				return "", domain.ErrNotFound
			}
			return "", fmt.Errorf("lookup admin user: %w", err)
		}
		target = user
	} else {
		users, err := s.store.Reader().ListAdminUsers(ctx)
		if err != nil {
			return "", fmt.Errorf("list admin users: %w", err)
		}
		if len(users) == 0 {
			return "", domain.ErrNotInitialized
		}
		target = users[0]
	}

	newHash, err := hashPassword(newPassword)
	if err != nil {
		return "", err
	}
	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		if err := q.UpdateAdminPassword(ctx, sqlcgen.UpdateAdminPasswordParams{
			PasswordHash: newHash,
			UpdatedAt:    nowStr,
			ID:           target.ID,
		}); err != nil {
			return err
		}
		return q.DeleteSessionsByUserID(ctx, target.ID)
	})
	if err != nil {
		return "", err
	}
	return target.Username, nil
}

// IssuedAPIToken contains the one-time plaintext token alongside its stored metadata.
type IssuedAPIToken struct {
	Token string              `json:"token"`
	Info  domain.APITokenInfo `json:"info"`
}

// CreateAPIToken issues a named, scoped Bearer API token. Only admin sessions may call this.
func (s *AuthService) CreateAPIToken(ctx context.Context, principal domain.Principal, name string, scope domain.TokenScope) (IssuedAPIToken, error) {
	if !principal.IsSession() {
		return IssuedAPIToken{}, domain.ErrForbidden
	}
	name = strings.TrimSpace(name)
	if name == "" || len(name) > 80 {
		return IssuedAPIToken{}, fmt.Errorf("%w: token name must be 1-80 characters", domain.ErrInvalidArgument)
	}
	if !scope.Valid() {
		return IssuedAPIToken{}, fmt.Errorf("%w: invalid token scope", domain.ErrInvalidArgument)
	}

	rawToken, tokenHash, err := generateOpaqueToken("at_")
	if err != nil {
		return IssuedAPIToken{}, err
	}
	prefix := rawToken
	if len(prefix) > 10 {
		prefix = prefix[:10]
	}

	now := s.now().UTC()
	row, err := s.store.Writer().CreateAPIToken(ctx, sqlcgen.CreateAPITokenParams{
		ID:          domain.NewID(domain.PrefixToken),
		Name:        name,
		Scope:       string(scope),
		TokenPrefix: prefix,
		TokenHash:   tokenHash,
		CreatedAt:   now.Format(time.RFC3339Nano),
	})
	if err != nil {
		return IssuedAPIToken{}, fmt.Errorf("create api token: %w", err)
	}

	return IssuedAPIToken{
		Token: rawToken,
		Info:  apiTokenFromRow(row),
	}, nil
}

// ListAPITokens returns all API token records (never returning hashes or plaintext).
func (s *AuthService) ListAPITokens(ctx context.Context, principal domain.Principal) ([]domain.APITokenInfo, error) {
	if !principal.IsSession() {
		return nil, domain.ErrForbidden
	}
	rows, err := s.store.Reader().ListAPITokens(ctx)
	if err != nil {
		return nil, fmt.Errorf("list api tokens: %w", err)
	}
	out := make([]domain.APITokenInfo, 0, len(rows))
	for _, r := range rows {
		out = append(out, apiTokenFromRow(r))
	}
	return out, nil
}

// RevokeAPIToken revokes an active API token by ID.
func (s *AuthService) RevokeAPIToken(ctx context.Context, principal domain.Principal, tokenID string) error {
	if !principal.IsSession() {
		return domain.ErrForbidden
	}
	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	n, err := s.store.Writer().RevokeAPIToken(ctx, sqlcgen.RevokeAPITokenParams{
		RevokedAt: &nowStr,
		ID:        tokenID,
	})
	if err != nil {
		return fmt.Errorf("revoke api token: %w", err)
	}
	if n == 0 {
		return domain.ErrNotFound
	}
	return nil
}

// AuthenticateBearerToken verifies a Bearer API token and records its last_used_at timestamp.
func (s *AuthService) AuthenticateBearerToken(ctx context.Context, rawToken string) (domain.Principal, error) {
	if strings.TrimSpace(rawToken) == "" {
		return domain.Principal{}, domain.ErrUnauthorized
	}
	row, err := s.store.Reader().GetAPITokenByHash(ctx, sha256Hex(rawToken))
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.Principal{}, domain.ErrUnauthorized
		}
		return domain.Principal{}, fmt.Errorf("lookup api token: %w", err)
	}
	if row.RevokedAt != nil {
		return domain.Principal{}, domain.ErrUnauthorized
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	_ = s.store.Writer().TouchAPIToken(ctx, sqlcgen.TouchAPITokenParams{
		LastUsedAt: &nowStr,
		ID:         row.ID,
	})

	return domain.Principal{
		Kind:      "api_token",
		TokenID:   row.ID,
		TokenName: row.Name,
		Scope:     domain.TokenScope(row.Scope),
	}, nil
}

func (s *AuthService) isRateLimited(clientKey string) bool {
	if clientKey == "" {
		return false
	}
	s.rateMu.Lock()
	defer s.rateMu.Unlock()
	cutoff := s.now().UTC().Add(-s.rateWindow)
	entries := pruneTimes(s.failedLogins[clientKey], cutoff)
	if len(entries) == 0 {
		delete(s.failedLogins, clientKey)
		return false
	}
	s.failedLogins[clientKey] = entries
	return len(entries) >= s.maxLoginFail
}

func (s *AuthService) recordLoginFailure(clientKey string) {
	if clientKey == "" {
		return
	}
	s.rateMu.Lock()
	defer s.rateMu.Unlock()
	now := s.now().UTC()
	cutoff := now.Add(-s.rateWindow)
	entries := pruneTimes(s.failedLogins[clientKey], cutoff)
	s.failedLogins[clientKey] = append(entries, now)
}

func (s *AuthService) clearLoginFailures(clientKey string) {
	if clientKey == "" {
		return
	}
	s.rateMu.Lock()
	delete(s.failedLogins, clientKey)
	s.rateMu.Unlock()
}

func pruneTimes(ts []time.Time, cutoff time.Time) []time.Time {
	if len(ts) == 0 {
		return nil
	}
	out := ts[:0]
	for _, t := range ts {
		if t.After(cutoff) {
			out = append(out, t)
		}
	}
	return out
}

func apiTokenFromRow(r sqlcgen.ApiToken) domain.APITokenInfo {
	createdAt, _ := time.Parse(time.RFC3339Nano, r.CreatedAt)
	info := domain.APITokenInfo{
		ID:          r.ID,
		Name:        r.Name,
		Scope:       domain.TokenScope(r.Scope),
		TokenPrefix: r.TokenPrefix,
		CreatedAt:   createdAt,
	}
	if r.LastUsedAt != nil {
		if t, err := time.Parse(time.RFC3339Nano, *r.LastUsedAt); err == nil {
			info.LastUsedAt = &t
		}
	}
	if r.RevokedAt != nil {
		if t, err := time.Parse(time.RFC3339Nano, *r.RevokedAt); err == nil {
			info.RevokedAt = &t
		}
	}
	return info
}

func hashPassword(password string) (string, error) {
	salt := make([]byte, argonSaltLen)
	if _, err := rand.Read(salt); err != nil {
		return "", fmt.Errorf("generate password salt: %w", err)
	}
	key := argon2.IDKey([]byte(password), salt, argonTime, argonMemory, argonThreads, argonKeyLen)
	return fmt.Sprintf("$argon2id$v=%d$m=%d,t=%d,p=%d$%s$%s",
		argon2.Version,
		argonMemory,
		argonTime,
		argonThreads,
		base64.RawStdEncoding.EncodeToString(salt),
		base64.RawStdEncoding.EncodeToString(key),
	), nil
}

func verifyPassword(password, encoded string) (bool, error) {
	parts := strings.Split(encoded, "$")
	if len(parts) != 6 || parts[1] != "argon2id" {
		return false, errors.New("invalid password hash format")
	}
	var memory, iterations uint32
	var threads uint8
	if _, err := fmt.Sscanf(parts[3], "m=%d,t=%d,p=%d", &memory, &iterations, &threads); err != nil {
		return false, fmt.Errorf("parse argon2 params: %w", err)
	}
	salt, err := base64.RawStdEncoding.DecodeString(parts[4])
	if err != nil {
		return false, fmt.Errorf("decode salt: %w", err)
	}
	expected, err := base64.RawStdEncoding.DecodeString(parts[5])
	if err != nil {
		return false, fmt.Errorf("decode hash: %w", err)
	}
	computed := argon2.IDKey([]byte(password), salt, iterations, memory, threads, uint32(len(expected)))
	return subtle.ConstantTimeCompare(computed, expected) == 1, nil
}

func generateOpaqueToken(prefix string) (raw string, hashHex string, err error) {
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		return "", "", fmt.Errorf("generate random token: %w", err)
	}
	raw = prefix + base64.RawURLEncoding.EncodeToString(buf)
	return raw, sha256Hex(raw), nil
}

func sha256Hex(s string) string {
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}
