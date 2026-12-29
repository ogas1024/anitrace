package httpapi

import (
	"context"
	"net/http"

	"github.com/danielgtaylor/huma/v2"

	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
)

func (s *Server) registerResourceRoutes(authedGroup *huma.Group, authSecurity []map[string][]string) {
	huma.Register(authedGroup, huma.Operation{
		OperationID: "inspect-resource",
		Method:      http.MethodPost,
		Path:        "/api/v1/resources/inspect",
		Summary:     "Inspect a supported resource URL (dmhy/Mikan/Nyaa) or raw release title into 8 draft tags",
		Tags:        []string{"Resources"},
		Security:    authSecurity,
	}, s.handleInspectResource)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "get-work-resource",
		Method:      http.MethodGet,
		Path:        "/api/v1/works/{id}/resource",
		Summary:     "Get the current saved resource note for a work",
		Tags:        []string{"Resources"},
		Security:    authSecurity,
	}, s.handleGetWorkResource)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "replace-work-resource",
		Method:      http.MethodPut,
		Path:        "/api/v1/works/{id}/resource",
		Summary:     "Replace the current resource note and confirmed 8-tag metadata for a work",
		Tags:        []string{"Resources"},
		Security:    authSecurity,
	}, s.handleReplaceWorkResource)
}

type InspectResourceInput struct {
	Body struct {
		_         struct{} `additionalProperties:"false"`
		SourceURL *string  `json:"source_url,omitempty" maxLength:"4096" nullable:"true" doc:"Public resource URL (dmhy, Mikan, or Nyaa); mutually exclusive with title."`
		Title     *string  `json:"title,omitempty" minLength:"1" maxLength:"1000" nullable:"true" doc:"Raw release title to parse without network I/O; mutually exclusive with source_url."`
	}
}

type InspectResourceOutput struct {
	Body domain.ResourceInspection
}

func (s *Server) handleInspectResource(ctx context.Context, in *InspectResourceInput) (*InspectResourceOutput, error) {
	res, err := s.deps.Resources.Inspect(ctx, core.InspectResourceInput{
		SourceURL: in.Body.SourceURL,
		Title:     in.Body.Title,
	})
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &InspectResourceOutput{Body: res}, nil
}

type GetWorkResourceInput struct {
	ID string `path:"id"`
}

type WorkResourceOutput struct {
	Body domain.ResourceNote
}

func (s *Server) handleGetWorkResource(ctx context.Context, in *GetWorkResourceInput) (*WorkResourceOutput, error) {
	note, err := s.deps.Resources.GetResourceNote(ctx, in.ID)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &WorkResourceOutput{Body: note}, nil
}

type ResourceTagsInput struct {
	_                 struct{} `additionalProperties:"false"`
	ReleaseGroups     []string `json:"release_groups,omitempty" maxItems:"8" nullable:"false"`
	Resolution        *string  `json:"resolution,omitempty" nullable:"true"`
	Source            *string  `json:"source,omitempty" nullable:"true"`
	VideoCodec        *string  `json:"video_codec,omitempty" nullable:"true"`
	VideoBitDepth     *int     `json:"video_bit_depth,omitempty" nullable:"true"`
	AudioCodecs       []string `json:"audio_codecs,omitempty" maxItems:"9" nullable:"false"`
	SubtitleLanguages []string `json:"subtitle_languages,omitempty" maxItems:"5" nullable:"false"`
	SubtitleTypes     []string `json:"subtitle_types,omitempty" maxItems:"3" nullable:"false"`
}

type ReplaceWorkResourceInput struct {
	ID   string `path:"id"`
	Body struct {
		_           struct{}           `additionalProperties:"false"`
		SourceURL   *string            `json:"source_url" maxLength:"4096" nullable:"true"`
		Note        string             `json:"note" maxLength:"2000"`
		SourceTitle *string            `json:"source_title,omitempty" maxLength:"1000" nullable:"true"`
		Tags        *ResourceTagsInput `json:"tags,omitempty"`
	}
}

func (s *Server) handleReplaceWorkResource(ctx context.Context, in *ReplaceWorkResourceInput) (*WorkResourceOutput, error) {
	principal, _ := principalFromContext(ctx)
	var tags *domain.ResourceTags
	if in.Body.Tags != nil {
		t := domain.ResourceTags{
			ReleaseGroups:     in.Body.Tags.ReleaseGroups,
			Resolution:        in.Body.Tags.Resolution,
			Source:            in.Body.Tags.Source,
			VideoCodec:        in.Body.Tags.VideoCodec,
			VideoBitDepth:     in.Body.Tags.VideoBitDepth,
			AudioCodecs:       in.Body.Tags.AudioCodecs,
			SubtitleLanguages: in.Body.Tags.SubtitleLanguages,
			SubtitleTypes:     in.Body.Tags.SubtitleTypes,
		}
		tags = &t
	}
	note, err := s.deps.Resources.ReplaceResourceNote(ctx, principal, in.ID, core.ReplaceResourceInput{
		SourceURL:   in.Body.SourceURL,
		SourceTitle: in.Body.SourceTitle,
		Tags:        tags,
		Note:        in.Body.Note,
	})
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &WorkResourceOutput{Body: note}, nil
}
