package httpapi

import (
	"context"
	"net/http"
	"strings"

	"github.com/danielgtaylor/huma/v2"

	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
)

func (s *Server) registerEmbyRoutes(authedGroup *huma.Group, authSecurity, sessionSecurity []map[string][]string) {
	// Emby webhook endpoint (authenticates via ?token= query param or X-Emby-Webhook-Secret / Bearer header).
	huma.Register(s.api, huma.Operation{
		OperationID:   "emby-webhook",
		Method:        http.MethodPost,
		Path:          "/api/v1/integrations/emby/webhook",
		Summary:       "Receive Emby webhook wakeup to trigger immediate UserData.Played watch poll",
		Tags:          []string{"Emby"},
		DefaultStatus: http.StatusAccepted,
		MaxBodyBytes:  256 * 1024,
	}, s.handleEmbyWebhook)

	// Emby integration configuration & triggers.
	huma.Register(authedGroup, huma.Operation{
		OperationID: "get-emby-status",
		Method:      http.MethodGet,
		Path:        "/api/v1/integrations/emby",
		Summary:     "Get Emby integration and watch sync status",
		Tags:        []string{"Emby"},
		Security:    authSecurity,
	}, s.handleGetEmbyStatus)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "configure-emby",
		Method:      http.MethodPut,
		Path:        "/api/v1/integrations/emby",
		Summary:     "Validate and save encrypted Emby connection and watch sync settings",
		Tags:        []string{"Emby"},
		Security:    sessionSecurity,
	}, s.handleConfigureEmby)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "disconnect-emby",
		Method:      http.MethodDelete,
		Path:        "/api/v1/integrations/emby",
		Summary:     "Disconnect Emby integration and clear stored API key",
		Tags:        []string{"Emby"},
		Security:    sessionSecurity,
	}, s.handleDisconnectEmby)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "rotate-emby-webhook-secret",
		Method:      http.MethodPost,
		Path:        "/api/v1/integrations/emby/webhook-secret/rotate",
		Summary:     "Rotate the Emby webhook wakeup secret",
		Tags:        []string{"Emby"},
		Security:    sessionSecurity,
	}, s.handleRotateEmbyWebhookSecret)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-emby-libraries",
		Method:      http.MethodGet,
		Path:        "/api/v1/integrations/emby/libraries",
		Summary:     "List available media libraries from configured Emby server",
		Tags:        []string{"Emby"},
		Security:    sessionSecurity,
	}, s.handleListEmbyLibraries)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-emby-users",
		Method:      http.MethodGet,
		Path:        "/api/v1/integrations/emby/users",
		Summary:     "List available users from configured Emby server",
		Tags:        []string{"Emby"},
		Security:    sessionSecurity,
	}, s.handleListEmbyUsers)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "trigger-emby-sync",
		Method:      http.MethodPost,
		Path:        "/api/v1/integrations/emby/sync",
		Summary:     "Enqueue an Emby library snapshot sync and auto-matching job",
		Tags:        []string{"Emby"},
		Security:    authSecurity,
	}, s.handleTriggerEmbySync)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "trigger-emby-watch-poll",
		Method:      http.MethodPost,
		Path:        "/api/v1/integrations/emby/watch-poll",
		Summary:     "Enqueue an immediate Emby UserData.Played watch poll job",
		Tags:        []string{"Emby"},
		Security:    authSecurity,
	}, s.handleTriggerEmbyWatchPoll)

	// Optional TMDB integration configuration.
	huma.Register(authedGroup, huma.Operation{
		OperationID: "get-tmdb-status",
		Method:      http.MethodGet,
		Path:        "/api/v1/integrations/tmdb",
		Summary:     "Get optional TMDB API configuration status",
		Tags:        []string{"TMDB"},
		Security:    authSecurity,
	}, s.handleGetTMDBStatus)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "configure-tmdb",
		Method:      http.MethodPut,
		Path:        "/api/v1/integrations/tmdb",
		Summary:     "Validate and save encrypted optional TMDB API key",
		Tags:        []string{"TMDB"},
		Security:    sessionSecurity,
	}, s.handleConfigureTMDB)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "disconnect-tmdb",
		Method:      http.MethodDelete,
		Path:        "/api/v1/integrations/tmdb",
		Summary:     "Remove stored optional TMDB API key",
		Tags:        []string{"TMDB"},
		Security:    sessionSecurity,
	}, s.handleDisconnectTMDB)

	// Local Emby snapshot picker for visual manual binding (Series -> Season incl. Season 00 -> Episodes).
	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-emby-catalog-items",
		Method:      http.MethodGet,
		Path:        "/api/v1/emby/items",
		Summary:     "Search synced local Emby movies and series for manual binding",
		Tags:        []string{"Emby"},
		Security:    authSecurity,
	}, s.handleListEmbyCatalogItems)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-emby-series-seasons",
		Method:      http.MethodGet,
		Path:        "/api/v1/emby/series/{series_id}/seasons",
		Summary:     "List synced Emby seasons (including Season 00 Specials) for a series",
		Tags:        []string{"Emby"},
		Security:    authSecurity,
	}, s.handleListEmbySeriesSeasons)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-emby-season-episodes",
		Method:      http.MethodGet,
		Path:        "/api/v1/emby/seasons/{season_id}/episodes",
		Summary:     "Preview actual synced Emby episodes inside a season",
		Tags:        []string{"Emby"},
		Security:    authSecurity,
	}, s.handleListEmbySeasonEpisodes)

	// Work media bindings & manual TMDB override.
	huma.Register(authedGroup, huma.Operation{
		OperationID: "set-work-media-bindings",
		Method:      http.MethodPut,
		Path:        "/api/v1/works/{id}/media-bindings",
		Summary:     "Save manually confirmed Emby media bindings (never overwritten by auto-scan)",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleSetWorkMediaBindings)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "delete-work-media-binding",
		Method:      http.MethodDelete,
		Path:        "/api/v1/works/{id}/media-bindings/{binding_id}",
		Summary:     "Delete a single media binding from a work",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleDeleteWorkMediaBinding)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "set-work-tmdb-override",
		Method:      http.MethodPut,
		Path:        "/api/v1/works/{id}/tmdb",
		Summary:     "Set or clear a manual TMDB movie/TV/season target override for a work",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleSetWorkTMDBOverride)
}

// --- DTOs & Handlers ---

type EmbyStatusOutput struct {
	Body domain.EmbyConfigStatus
}

func (s *Server) handleGetEmbyStatus(ctx context.Context, _ *struct{}) (*EmbyStatusOutput, error) {
	st, err := s.deps.Emby.GetEmbyStatus(ctx)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &EmbyStatusOutput{Body: st}, nil
}

type ConfigureEmbyInput struct {
	Body struct {
		BaseURL          string   `json:"base_url,omitempty" maxLength:"512"`
		APIKey           string   `json:"api_key,omitempty" maxLength:"512"`
		LibraryIDs       []string `json:"library_ids,omitempty"`
		WatchSyncEnabled *bool    `json:"watch_sync_enabled,omitempty"`
		WatchUserID      *string  `json:"watch_user_id,omitempty" maxLength:"200"`
		WatchPollMinutes *int     `json:"watch_poll_minutes,omitempty" minimum:"1" maximum:"1440"`
	}
}

func (s *Server) handleConfigureEmby(ctx context.Context, in *ConfigureEmbyInput) (*EmbyStatusOutput, error) {
	principal, _ := principalFromContext(ctx)
	st, err := s.deps.Emby.ConfigureEmby(ctx, principal, core.ConfigureEmbyInput{
		BaseURL:          in.Body.BaseURL,
		APIKey:           in.Body.APIKey,
		LibraryIDs:       in.Body.LibraryIDs,
		WatchSyncEnabled: in.Body.WatchSyncEnabled,
		WatchUserID:      in.Body.WatchUserID,
		WatchPollMinutes: in.Body.WatchPollMinutes,
	})
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &EmbyStatusOutput{Body: st}, nil
}

func (s *Server) handleDisconnectEmby(ctx context.Context, _ *struct{}) (*OKOutput, error) {
	principal, _ := principalFromContext(ctx)
	if err := s.deps.Emby.DisconnectEmby(ctx, principal); err != nil {
		return nil, mapDomainError(err)
	}
	out := &OKOutput{}
	out.Body.OK = true
	return out, nil
}

func (s *Server) handleRotateEmbyWebhookSecret(ctx context.Context, _ *struct{}) (*EmbyStatusOutput, error) {
	principal, _ := principalFromContext(ctx)
	st, err := s.deps.Emby.RotateWebhookSecret(ctx, principal)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &EmbyStatusOutput{Body: st}, nil
}

type ListEmbyLibrariesOutput struct {
	Body struct {
		Libraries []domain.EmbyLibraryInfo `json:"libraries"`
	}
}

func (s *Server) handleListEmbyLibraries(ctx context.Context, _ *struct{}) (*ListEmbyLibrariesOutput, error) {
	principal, _ := principalFromContext(ctx)
	libs, err := s.deps.Emby.ListEmbyLibraries(ctx, principal)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &ListEmbyLibrariesOutput{}
	out.Body.Libraries = libs
	return out, nil
}

type ListEmbyUsersOutput struct {
	Body struct {
		Users []domain.EmbyUserInfo `json:"users"`
	}
}

func (s *Server) handleListEmbyUsers(ctx context.Context, _ *struct{}) (*ListEmbyUsersOutput, error) {
	principal, _ := principalFromContext(ctx)
	users, err := s.deps.Emby.ListEmbyUsers(ctx, principal)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &ListEmbyUsersOutput{}
	out.Body.Users = users
	return out, nil
}

func (s *Server) handleTriggerEmbySync(ctx context.Context, _ *struct{}) (*TriggerSyncOutput, error) {
	principal, _ := principalFromContext(ctx)
	job, err := s.deps.Emby.TriggerEmbySync(ctx, principal)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &TriggerSyncOutput{Body: job}, nil
}

func (s *Server) handleTriggerEmbyWatchPoll(ctx context.Context, _ *struct{}) (*TriggerSyncOutput, error) {
	principal, _ := principalFromContext(ctx)
	job, err := s.deps.Emby.TriggerEmbyWatchPoll(ctx, principal)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &TriggerSyncOutput{Body: job}, nil
}

type EmbyWebhookPayload struct {
	Event  string `json:"Event,omitempty"`
	Server *struct {
		ID string `json:"Id,omitempty"`
	} `json:"Server,omitempty"`
	User *struct {
		ID string `json:"Id,omitempty"`
	} `json:"User,omitempty"`
	Item *struct {
		ID       string `json:"Id,omitempty"`
		Type     string `json:"Type,omitempty"`
		UserData *struct {
			Played *bool `json:"Played,omitempty"`
		} `json:"UserData,omitempty"`
	} `json:"Item,omitempty"`
	PlaybackInfo *struct {
		PlayedToCompletion *bool `json:"PlayedToCompletion,omitempty"`
	} `json:"PlaybackInfo,omitempty"`
}

type EmbyWebhookHTTPInput struct {
	QueryToken     string              `query:"token"`
	EmbySecret     string              `header:"X-Emby-Webhook-Secret"`
	AniTraceSecret string              `header:"X-AniTrace-Webhook-Secret"`
	Authorization  string              `header:"Authorization"`
	Body           *EmbyWebhookPayload `required:"false"`
}

type EmbyWebhookOutput struct {
	Body domain.EmbyWebhookResult
}

func (s *Server) handleEmbyWebhook(ctx context.Context, in *EmbyWebhookHTTPInput) (*EmbyWebhookOutput, error) {
	token := strings.TrimSpace(in.EmbySecret)
	if token == "" {
		token = strings.TrimSpace(in.AniTraceSecret)
	}
	if token == "" && strings.HasPrefix(strings.ToLower(strings.TrimSpace(in.Authorization)), "bearer ") {
		token = strings.TrimSpace(in.Authorization[7:])
	}
	if token == "" {
		token = strings.TrimSpace(in.QueryToken)
	}

	req := core.EmbyWebhookInput{Token: token}
	if in.Body != nil {
		req.Event = in.Body.Event
		if in.Body.Server != nil {
			req.ServerID = in.Body.Server.ID
		}
		if in.Body.User != nil {
			req.UserID = in.Body.User.ID
		}
		if in.Body.Item != nil {
			req.ItemID = in.Body.Item.ID
			req.ItemType = in.Body.Item.Type
			if in.Body.Item.UserData != nil {
				req.Played = in.Body.Item.UserData.Played
			}
		}
		if in.Body.PlaybackInfo != nil {
			req.PlayedToCompletion = in.Body.PlaybackInfo.PlayedToCompletion
		}
	}

	res, err := s.deps.Emby.HandleWebhook(ctx, req)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &EmbyWebhookOutput{Body: res}, nil
}

type TMDBStatusOutput struct {
	Body domain.TMDBConfigStatus
}

func (s *Server) handleGetTMDBStatus(ctx context.Context, _ *struct{}) (*TMDBStatusOutput, error) {
	st, err := s.deps.Emby.GetTMDBStatus(ctx)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &TMDBStatusOutput{Body: st}, nil
}

type ConfigureTMDBInput struct {
	Body struct {
		APIKey string `json:"api_key" minLength:"1" maxLength:"512"`
	}
}

func (s *Server) handleConfigureTMDB(ctx context.Context, in *ConfigureTMDBInput) (*TMDBStatusOutput, error) {
	principal, _ := principalFromContext(ctx)
	st, err := s.deps.Emby.ConfigureTMDB(ctx, principal, in.Body.APIKey)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &TMDBStatusOutput{Body: st}, nil
}

func (s *Server) handleDisconnectTMDB(ctx context.Context, _ *struct{}) (*OKOutput, error) {
	principal, _ := principalFromContext(ctx)
	if err := s.deps.Emby.DisconnectTMDB(ctx, principal); err != nil {
		return nil, mapDomainError(err)
	}
	out := &OKOutput{}
	out.Body.OK = true
	return out, nil
}

type ListEmbyCatalogInput struct {
	Kind  string `query:"kind" enum:",movie,series"`
	Query string `query:"q"`
	Limit int64  `query:"limit" default:"50" minimum:"1" maximum:"200"`
}

type ListEmbyCatalogOutput struct {
	Body struct {
		Items []domain.EmbyCatalogItem `json:"items"`
	}
}

func (s *Server) handleListEmbyCatalogItems(ctx context.Context, in *ListEmbyCatalogInput) (*ListEmbyCatalogOutput, error) {
	items, err := s.deps.Emby.ListCatalogItems(ctx, in.Kind, in.Query, in.Limit)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &ListEmbyCatalogOutput{}
	out.Body.Items = items
	return out, nil
}

type ListEmbySeriesSeasonsInput struct {
	SeriesID string `path:"series_id"`
}

type ListEmbySeriesSeasonsOutput struct {
	Body struct {
		Seasons []domain.EmbySeasonPreview `json:"seasons"`
	}
}

func (s *Server) handleListEmbySeriesSeasons(ctx context.Context, in *ListEmbySeriesSeasonsInput) (*ListEmbySeriesSeasonsOutput, error) {
	seasons, err := s.deps.Emby.ListSeriesSeasons(ctx, in.SeriesID)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &ListEmbySeriesSeasonsOutput{}
	out.Body.Seasons = seasons
	return out, nil
}

type ListEmbySeasonEpisodesInput struct {
	SeasonID string `path:"season_id"`
}

type ListEmbySeasonEpisodesOutput struct {
	Body struct {
		Episodes []domain.EmbyEpisodePreview `json:"episodes"`
	}
}

func (s *Server) handleListEmbySeasonEpisodes(ctx context.Context, in *ListEmbySeasonEpisodesInput) (*ListEmbySeasonEpisodesOutput, error) {
	episodes, err := s.deps.Emby.ListSeasonEpisodes(ctx, in.SeasonID)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &ListEmbySeasonEpisodesOutput{}
	out.Body.Episodes = episodes
	return out, nil
}

type ManualMediaBindingDTO struct {
	EmbyItemID   string `json:"emby_item_id" minLength:"1" maxLength:"200"`
	Kind         string `json:"kind" enum:"movie,season"`
	EpisodeStart *int64 `json:"episode_start,omitempty" minimum:"1"`
	EpisodeEnd   *int64 `json:"episode_end,omitempty" minimum:"1"`
}

type SetWorkMediaBindingsInput struct {
	ID   string `path:"id"`
	Body struct {
		Bindings []ManualMediaBindingDTO `json:"bindings"`
	}
}

type SetWorkMediaBindingsOutput struct {
	Body struct {
		Bindings    []domain.MediaBinding `json:"bindings"`
		MediaStatus domain.MediaStatus    `json:"media_status"`
	}
}

func (s *Server) handleSetWorkMediaBindings(ctx context.Context, in *SetWorkMediaBindingsInput) (*SetWorkMediaBindingsOutput, error) {
	principal, _ := principalFromContext(ctx)
	inputs := make([]core.ManualMediaBindingInput, 0, len(in.Body.Bindings))
	for _, b := range in.Body.Bindings {
		inputs = append(inputs, core.ManualMediaBindingInput{
			EmbyItemID:   b.EmbyItemID,
			Kind:         domain.MediaBindingKind(b.Kind),
			EpisodeStart: b.EpisodeStart,
			EpisodeEnd:   b.EpisodeEnd,
		})
	}
	bindings, status, err := s.deps.Emby.SetManualMediaBindings(ctx, principal, in.ID, inputs)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &SetWorkMediaBindingsOutput{}
	out.Body.Bindings = bindings
	out.Body.MediaStatus = status
	return out, nil
}

type DeleteWorkMediaBindingInput struct {
	ID        string `path:"id"`
	BindingID string `path:"binding_id"`
}

type DeleteWorkMediaBindingOutput struct {
	Body struct {
		OK          bool               `json:"ok"`
		MediaStatus domain.MediaStatus `json:"media_status"`
	}
}

func (s *Server) handleDeleteWorkMediaBinding(ctx context.Context, in *DeleteWorkMediaBindingInput) (*DeleteWorkMediaBindingOutput, error) {
	principal, _ := principalFromContext(ctx)
	status, err := s.deps.Emby.DeleteMediaBinding(ctx, principal, in.ID, in.BindingID)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &DeleteWorkMediaBindingOutput{}
	out.Body.OK = true
	out.Body.MediaStatus = status
	return out, nil
}

type SetWorkTMDBOverrideInput struct {
	ID   string `path:"id"`
	Body struct {
		Target string `json:"target" maxLength:"512"`
	}
}

func (s *Server) handleSetWorkTMDBOverride(ctx context.Context, in *SetWorkTMDBOverrideInput) (*WorkOutput, error) {
	principal, _ := principalFromContext(ctx)
	work, err := s.deps.Emby.SetWorkTMDBOverride(ctx, principal, in.ID, in.Body.Target)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &WorkOutput{Body: work}, nil
}
