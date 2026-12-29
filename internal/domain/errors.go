package domain

import "errors"

var (
	ErrUnauthorized         = errors.New("unauthorized")
	ErrForbidden            = errors.New("forbidden")
	ErrNotFound             = errors.New("not found")
	ErrConflict             = errors.New("conflict")
	ErrInvalidArgument      = errors.New("invalid argument")
	ErrValidation           = errors.New("validation error")
	ErrRateLimited          = errors.New("too many attempts, try again later")
	ErrAlreadySetup         = errors.New("admin account already initialized")
	ErrNotInitialized       = errors.New("admin account not initialized")
	ErrUnsafeURL            = errors.New("unsafe or disallowed target URL")
	ErrSecretKeyMissing     = errors.New("ANITRACE_SECRET_KEY is required")
	ErrBangumiNotConfigured = errors.New("bangumi access token is not configured")
	ErrBangumiAuthPaused    = errors.New("bangumi authentication failed or expired")
	ErrUpstream             = errors.New("upstream service error")
	ErrSourceUnsupported    = errors.New("resource source is not supported for automatic fetching")
	ErrSourceUnavailable    = errors.New("resource source is unavailable")
	ErrEmbyNotConfigured    = errors.New("emby server is not configured")
	ErrTMDBNotConfigured    = errors.New("tmdb API key is not configured")
)
