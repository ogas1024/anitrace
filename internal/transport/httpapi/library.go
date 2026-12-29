package httpapi

import (
	"context"
	"net/http"
	"strings"

	"github.com/danielgtaylor/huma/v2"

	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
)

func (s *Server) registerLibraryRoutes(authedGroup *huma.Group, authSecurity, sessionSecurity []map[string][]string) {
	// Bangumi integration & queue diagnostics
	huma.Register(authedGroup, huma.Operation{
		OperationID: "get-bangumi-status",
		Method:      http.MethodGet,
		Path:        "/api/v1/integrations/bangumi",
		Summary:     "Get Bangumi connection and sync status",
		Tags:        []string{"Bangumi"},
		Security:    authSecurity,
	}, s.handleGetBangumiStatus)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "configure-bangumi",
		Method:      http.MethodPut,
		Path:        "/api/v1/integrations/bangumi",
		Summary:     "Validate and save encrypted Bangumi access token",
		Tags:        []string{"Bangumi"},
		Security:    sessionSecurity,
	}, s.handleConfigureBangumi)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "disconnect-bangumi",
		Method:      http.MethodDelete,
		Path:        "/api/v1/integrations/bangumi",
		Summary:     "Remove stored Bangumi access token",
		Tags:        []string{"Bangumi"},
		Security:    sessionSecurity,
	}, s.handleDisconnectBangumi)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "trigger-bangumi-sync",
		Method:      http.MethodPost,
		Path:        "/api/v1/integrations/bangumi/sync",
		Summary:     "Enqueue a Bangumi full collection sync",
		Tags:        []string{"Bangumi"},
		Security:    authSecurity,
	}, s.handleTriggerBangumiSync)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-jobs",
		Method:      http.MethodGet,
		Path:        "/api/v1/jobs",
		Summary:     "List recent background worker queue jobs",
		Tags:        []string{"Jobs"},
		Security:    authSecurity,
	}, s.handleListJobs)

	// Collection wall, work detail, optimistic writes, and read-only Bangumi search
	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-works",
		Method:      http.MethodGet,
		Path:        "/api/v1/works",
		Summary:     "List local collected works with status, media_status, and FTS5 search",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleListWorks)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "recommend-wish-works",
		Method:      http.MethodGet,
		Path:        "/api/v1/works/recommendations",
		Summary:     "Recommend random works from the wish list",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleRecommendWishWorks)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "get-work-detail",
		Method:      http.MethodGet,
		Path:        "/api/v1/works/{id}",
		Summary:     "Get work details and cached episodes",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleGetWorkDetail)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "set-work-status",
		Method:      http.MethodPut,
		Path:        "/api/v1/works/{id}/status",
		Summary:     "Optimistically update work collection status and enqueue Bangumi write",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleSetWorkStatus)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "set-work-status-by-subject",
		Method:      http.MethodPut,
		Path:        "/api/v1/works/by-subject/{subject_id}/status",
		Summary:     "Optimistically add or update work collection status by Bangumi subject ID",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleSetWorkStatusBySubject)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "set-episode-status",
		Method:      http.MethodPut,
		Path:        "/api/v1/works/{id}/episodes/{episode_id}",
		Summary:     "Optimistically update a single episode status and enqueue Bangumi write",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleSetEpisodeStatus)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "mark-episodes-up-to",
		Method:      http.MethodPost,
		Path:        "/api/v1/works/{id}/episodes/mark-up-to",
		Summary:     "Optimistically mark main episodes up to sort number as watched",
		Tags:        []string{"Works"},
		Security:    authSecurity,
	}, s.handleMarkEpisodesUpTo)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "search-bangumi",
		Method:      http.MethodGet,
		Path:        "/api/v1/search/bangumi",
		Summary:     "Read-only Bangumi anime search (20 items/page)",
		Tags:        []string{"Search"},
		Security:    authSecurity,
	}, s.handleSearchBangumi)
}

type BangumiStatusOutput struct {
	Body domain.BangumiConfigStatus
}

func (s *Server) handleGetBangumiStatus(ctx context.Context, _ *struct{}) (*BangumiStatusOutput, error) {
	st, err := s.deps.Library.GetBangumiStatus(ctx)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &BangumiStatusOutput{Body: st}, nil
}

type ConfigureBangumiInput struct {
	Body struct {
		Token string `json:"token" minLength:"1" maxLength:"512"`
	}
}

func (s *Server) handleConfigureBangumi(ctx context.Context, in *ConfigureBangumiInput) (*BangumiStatusOutput, error) {
	principal, _ := principalFromContext(ctx)
	st, err := s.deps.Library.ConfigureBangumi(ctx, principal, in.Body.Token)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &BangumiStatusOutput{Body: st}, nil
}

type OKOutput struct {
	Body struct {
		OK bool `json:"ok"`
	}
}

func (s *Server) handleDisconnectBangumi(ctx context.Context, _ *struct{}) (*OKOutput, error) {
	principal, _ := principalFromContext(ctx)
	if err := s.deps.Library.DisconnectBangumi(ctx, principal); err != nil {
		return nil, mapDomainError(err)
	}
	out := &OKOutput{}
	out.Body.OK = true
	return out, nil
}

type TriggerSyncOutput struct {
	Body domain.JobInfo
}

func (s *Server) handleTriggerBangumiSync(ctx context.Context, _ *struct{}) (*TriggerSyncOutput, error) {
	principal, _ := principalFromContext(ctx)
	job, err := s.deps.Library.TriggerBangumiSync(ctx, principal)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &TriggerSyncOutput{Body: job}, nil
}

type ListJobsInput struct {
	Limit int64 `query:"limit" default:"20" minimum:"1" maximum:"100"`
}

type ListJobsOutput struct {
	Body struct {
		Jobs []domain.JobInfo `json:"jobs"`
	}
}

func (s *Server) handleListJobs(ctx context.Context, in *ListJobsInput) (*ListJobsOutput, error) {
	jobs, err := s.deps.Library.ListRecentJobs(ctx, in.Limit)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &ListJobsOutput{}
	out.Body.Jobs = jobs
	return out, nil
}

type ListWorksInput struct {
	Status      string `query:"status" enum:",wish,watching,completed,on_hold,dropped"`
	MediaStatus string `query:"media_status" enum:",in_library,missing,ambiguous,unknown"`
	Query       string `query:"q"`
	Page        int    `query:"page" default:"1" minimum:"1"`
	PageSize    int    `query:"page_size" default:"24" minimum:"1" maximum:"100"`
}

type ListWorksOutput struct {
	Body domain.WorkListPage
}

func (s *Server) handleListWorks(ctx context.Context, in *ListWorksInput) (*ListWorksOutput, error) {
	filter := core.ListWorksFilter{
		Query:    in.Query,
		Page:     in.Page,
		PageSize: in.PageSize,
	}
	if sVal := strings.TrimSpace(in.Status); sVal != "" {
		st := domain.CollectionStatus(sVal)
		filter.Status = &st
	}
	if mVal := strings.TrimSpace(in.MediaStatus); mVal != "" {
		ms := domain.MediaStatus(mVal)
		filter.MediaStatus = &ms
	}
	page, err := s.deps.Library.ListWorks(ctx, filter)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &ListWorksOutput{Body: page}, nil
}

type RecommendWishInput struct {
	Limit int `query:"limit" default:"3" minimum:"1" maximum:"12"`
}

type RecommendWishOutput struct {
	Body struct {
		Items []domain.Work `json:"items"`
	}
}

func (s *Server) handleRecommendWishWorks(ctx context.Context, in *RecommendWishInput) (*RecommendWishOutput, error) {
	items, err := s.deps.Library.RecommendWishWorks(ctx, in.Limit)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &RecommendWishOutput{}
	out.Body.Items = items
	return out, nil
}

type GetWorkDetailInput struct {
	ID              string `path:"id"`
	RefreshEpisodes bool   `query:"refresh_episodes"`
}

type WorkDetailOutput struct {
	Body domain.WorkDetail
}

func (s *Server) handleGetWorkDetail(ctx context.Context, in *GetWorkDetailInput) (*WorkDetailOutput, error) {
	detail, err := s.deps.Library.GetWorkDetail(ctx, in.ID, in.RefreshEpisodes)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &WorkDetailOutput{Body: detail}, nil
}

type SetWorkStatusInput struct {
	ID   string `path:"id"`
	Body struct {
		Status string `json:"status" enum:"wish,watching,completed,on_hold,dropped"`
	}
}

type WorkOutput struct {
	Body domain.Work
}

func (s *Server) handleSetWorkStatus(ctx context.Context, in *SetWorkStatusInput) (*WorkOutput, error) {
	principal, _ := principalFromContext(ctx)
	work, err := s.deps.Library.SetWorkStatus(ctx, principal, in.ID, domain.CollectionStatus(in.Body.Status))
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &WorkOutput{Body: work}, nil
}

type SetWorkStatusBySubjectInput struct {
	SubjectID int64 `path:"subject_id" minimum:"1"`
	Body      struct {
		Status        string   `json:"status" enum:"wish,watching,completed,on_hold,dropped"`
		Name          string   `json:"name,omitempty"`
		NameCN        string   `json:"name_cn,omitempty"`
		ImageURL      string   `json:"image_url,omitempty"`
		Summary       string   `json:"summary,omitempty"`
		AirDate       string   `json:"air_date,omitempty"`
		TotalEpisodes int64    `json:"total_episodes,omitempty"`
		Score         *float64 `json:"score,omitempty"`
		Rank          *int64   `json:"rank,omitempty"`
	}
}

func (s *Server) handleSetWorkStatusBySubject(ctx context.Context, in *SetWorkStatusBySubjectInput) (*WorkOutput, error) {
	principal, _ := principalFromContext(ctx)
	work, err := s.deps.Library.SetWorkStatusBySubject(ctx, principal, core.SetWorkStatusBySubjectInput{
		BangumiSubjectID: in.SubjectID,
		Status:           domain.CollectionStatus(in.Body.Status),
		Name:             in.Body.Name,
		NameCN:           in.Body.NameCN,
		ImageURL:         in.Body.ImageURL,
		Summary:          in.Body.Summary,
		AirDate:          in.Body.AirDate,
		TotalEpisodes:    in.Body.TotalEpisodes,
		Score:            in.Body.Score,
		Rank:             in.Body.Rank,
	})
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &WorkOutput{Body: work}, nil
}

type SetEpisodeStatusInput struct {
	ID        string `path:"id"`
	EpisodeID string `path:"episode_id"`
	Body      struct {
		Status string `json:"status" enum:"uncollected,wish,completed,dropped"`
	}
}

type EpisodeOutput struct {
	Body domain.Episode
}

func (s *Server) handleSetEpisodeStatus(ctx context.Context, in *SetEpisodeStatusInput) (*EpisodeOutput, error) {
	principal, _ := principalFromContext(ctx)
	ep, err := s.deps.Library.SetEpisodeStatus(ctx, principal, in.ID, in.EpisodeID, domain.EpisodeStatus(in.Body.Status))
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &EpisodeOutput{Body: ep}, nil
}

type MarkEpisodesUpToInput struct {
	ID   string `path:"id"`
	Body struct {
		UpToSort float64 `json:"up_to_sort" minimum:"0.1"`
	}
}

type EpisodesOutput struct {
	Body struct {
		Episodes []domain.Episode `json:"episodes"`
	}
}

func (s *Server) handleMarkEpisodesUpTo(ctx context.Context, in *MarkEpisodesUpToInput) (*EpisodesOutput, error) {
	principal, _ := principalFromContext(ctx)
	eps, err := s.deps.Library.MarkEpisodesUpTo(ctx, principal, in.ID, in.Body.UpToSort)
	if err != nil {
		return nil, mapDomainError(err)
	}
	out := &EpisodesOutput{}
	out.Body.Episodes = eps
	return out, nil
}

type SearchBangumiInput struct {
	Query string `query:"q" minLength:"1"`
	Page  int    `query:"page" default:"1" minimum:"1"`
}

type SearchBangumiOutput struct {
	Body domain.BangumiSearchResult
}

func (s *Server) handleSearchBangumi(ctx context.Context, in *SearchBangumiInput) (*SearchBangumiOutput, error) {
	res, err := s.deps.Library.SearchBangumi(ctx, in.Query, in.Page)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &SearchBangumiOutput{Body: res}, nil
}
