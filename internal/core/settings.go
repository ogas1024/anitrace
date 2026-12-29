package core

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"strings"
	"time"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
	"github.com/ogas1024/anitrace/internal/adapter/proxyhttp"
	"github.com/ogas1024/anitrace/internal/domain"
	"github.com/ogas1024/anitrace/internal/store"
	"github.com/ogas1024/anitrace/internal/store/sqlcgen"
)

const (
	settingKeyPreferences   = "app_preferences"
	settingKeyOutboundProxy = "outbound_proxy"
)

type storedPreferences struct {
	ShowBangumiRating bool `json:"show_bangumi_rating"`
}

type storedOutboundProxy struct {
	EncryptedURL  string `json:"encrypted_url"`
	UseForBangumi bool   `json:"use_for_bangumi"`
	UseForScraper bool   `json:"use_for_scraper"`
	UseForTMDB    bool   `json:"use_for_tmdb"`
}

// UpdateSettingsInput carries partial updates to application preferences and outbound proxy config.
type UpdateSettingsInput struct {
	ShowBangumiRating *bool
	ProxyURL          *string // nil = keep existing; "" = clear; non-empty = validate & encrypt
	UseForBangumi     *bool
	UseForScraper     *bool
	UseForTMDB        *bool
}

// SettingsService manages encrypted application settings and outbound proxy configuration.
type SettingsService struct {
	store *store.Store
	box   *crypto.Box
	now   func() time.Time
}

// NewSettingsService constructs a SettingsService backed by st and AES-256-GCM box.
func NewSettingsService(st *store.Store, box *crypto.Box) *SettingsService {
	return &SettingsService{
		store: st,
		box:   box,
		now:   func() time.Time { return time.Now().UTC() },
	}
}

// GetSettings returns the current application settings with any proxy credentials redacted.
func (s *SettingsService) GetSettings(ctx context.Context) (domain.AppSettings, error) {
	prefs, prefUpdated, err := s.loadPreferences(ctx)
	if err != nil {
		return domain.AppSettings{}, err
	}
	proxyCfg, proxyUpdated, err := s.loadDecryptedProxy(ctx)
	if err != nil {
		return domain.AppSettings{}, err
	}

	var latest *time.Time
	if prefUpdated != nil {
		latest = prefUpdated
	}
	if proxyUpdated != nil && (latest == nil || proxyUpdated.After(*latest)) {
		latest = proxyUpdated
	}

	maskedURL := maskProxyURL(proxyCfg.URL)
	return domain.AppSettings{
		ShowBangumiRating: prefs.ShowBangumiRating,
		Proxy: domain.OutboundProxyConfig{
			URL:           maskedURL,
			UseForBangumi: proxyCfg.UseForBangumi,
			UseForScraper: proxyCfg.UseForScraper,
			UseForTMDB:    proxyCfg.UseForTMDB,
		},
		HasProxyURL: proxyCfg.URL != "",
		UpdatedAt:   latest,
	}, nil
}

// UpdateSettings updates preferences and/or encrypted outbound proxy settings.
// Only admin sessions may modify settings (API tokens are forbidden).
func (s *SettingsService) UpdateSettings(ctx context.Context, principal domain.Principal, in UpdateSettingsInput) (domain.AppSettings, error) {
	if !principal.IsSession() {
		return domain.AppSettings{}, domain.ErrForbidden
	}

	prefs, _, err := s.loadPreferences(ctx)
	if err != nil {
		return domain.AppSettings{}, err
	}
	storedProxy, err := s.loadStoredProxy(ctx)
	if err != nil {
		return domain.AppSettings{}, err
	}

	if in.ShowBangumiRating != nil {
		prefs.ShowBangumiRating = *in.ShowBangumiRating
	}
	if in.ProxyURL != nil {
		rawURL := strings.TrimSpace(*in.ProxyURL)
		if err := proxyhttp.ValidateProxyURL(rawURL); err != nil {
			return domain.AppSettings{}, err
		}
		enc, err := s.box.EncryptString(rawURL)
		if err != nil {
			return domain.AppSettings{}, fmt.Errorf("encrypt proxy URL: %w", err)
		}
		storedProxy.EncryptedURL = enc
	}
	if in.UseForBangumi != nil {
		storedProxy.UseForBangumi = *in.UseForBangumi
	}
	if in.UseForScraper != nil {
		storedProxy.UseForScraper = *in.UseForScraper
	}
	if in.UseForTMDB != nil {
		storedProxy.UseForTMDB = *in.UseForTMDB
	}

	prefsJSON, err := json.Marshal(prefs)
	if err != nil {
		return domain.AppSettings{}, fmt.Errorf("marshal preferences: %w", err)
	}
	proxyJSON, err := json.Marshal(storedProxy)
	if err != nil {
		return domain.AppSettings{}, fmt.Errorf("marshal proxy config: %w", err)
	}

	nowStr := s.now().UTC().Format(time.RFC3339Nano)
	err = s.store.WriteTx(ctx, func(q *sqlcgen.Queries) error {
		if err := q.UpsertSetting(ctx, sqlcgen.UpsertSettingParams{
			Key:       settingKeyPreferences,
			ValueJson: string(prefsJSON),
			UpdatedAt: nowStr,
		}); err != nil {
			return err
		}
		return q.UpsertSetting(ctx, sqlcgen.UpsertSettingParams{
			Key:       settingKeyOutboundProxy,
			ValueJson: string(proxyJSON),
			UpdatedAt: nowStr,
		})
	})
	if err != nil {
		return domain.AppSettings{}, fmt.Errorf("save settings: %w", err)
	}
	return s.GetSettings(ctx)
}

// GetDecryptedProxyConfig returns the decrypted outbound proxy config for internal adapters.
func (s *SettingsService) GetDecryptedProxyConfig(ctx context.Context) (domain.OutboundProxyConfig, error) {
	cfg, _, err := s.loadDecryptedProxy(ctx)
	return cfg, err
}

func (s *SettingsService) loadPreferences(ctx context.Context) (storedPreferences, *time.Time, error) {
	row, err := s.store.Reader().GetSetting(ctx, settingKeyPreferences)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return storedPreferences{}, nil, nil
		}
		return storedPreferences{}, nil, fmt.Errorf("get preferences: %w", err)
	}
	var prefs storedPreferences
	if err := json.Unmarshal([]byte(row.ValueJson), &prefs); err != nil {
		return storedPreferences{}, nil, fmt.Errorf("decode preferences: %w", err)
	}
	var updated *time.Time
	if t, err := time.Parse(time.RFC3339Nano, row.UpdatedAt); err == nil {
		updated = &t
	}
	return prefs, updated, nil
}

func (s *SettingsService) loadStoredProxy(ctx context.Context) (storedOutboundProxy, error) {
	row, err := s.store.Reader().GetSetting(ctx, settingKeyOutboundProxy)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return storedOutboundProxy{}, nil
		}
		return storedOutboundProxy{}, fmt.Errorf("get outbound proxy: %w", err)
	}
	var stored storedOutboundProxy
	if err := json.Unmarshal([]byte(row.ValueJson), &stored); err != nil {
		return storedOutboundProxy{}, fmt.Errorf("decode outbound proxy: %w", err)
	}
	return stored, nil
}

func (s *SettingsService) loadDecryptedProxy(ctx context.Context) (domain.OutboundProxyConfig, *time.Time, error) {
	row, err := s.store.Reader().GetSetting(ctx, settingKeyOutboundProxy)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return domain.OutboundProxyConfig{}, nil, nil
		}
		return domain.OutboundProxyConfig{}, nil, fmt.Errorf("get outbound proxy: %w", err)
	}
	var stored storedOutboundProxy
	if err := json.Unmarshal([]byte(row.ValueJson), &stored); err != nil {
		return domain.OutboundProxyConfig{}, nil, fmt.Errorf("decode outbound proxy: %w", err)
	}
	plainURL, err := s.box.DecryptString(stored.EncryptedURL)
	if err != nil {
		return domain.OutboundProxyConfig{}, nil, fmt.Errorf("decrypt proxy URL: %w", err)
	}
	var updated *time.Time
	if t, err := time.Parse(time.RFC3339Nano, row.UpdatedAt); err == nil {
		updated = &t
	}
	return domain.OutboundProxyConfig{
		URL:           plainURL,
		UseForBangumi: stored.UseForBangumi,
		UseForScraper: stored.UseForScraper,
		UseForTMDB:    stored.UseForTMDB,
	}, updated, nil
}

func maskProxyURL(raw string) string {
	if raw == "" {
		return ""
	}
	u, err := url.Parse(raw)
	if err != nil {
		return "***"
	}
	if u.User != nil {
		u.User = url.UserPassword(u.User.Username(), "REDACTED")
	}
	return u.String()
}
