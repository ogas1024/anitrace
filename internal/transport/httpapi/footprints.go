package httpapi

import (
	"context"
	"net/http"

	"github.com/danielgtaylor/huma/v2"

	"github.com/ogas1024/anitrace/internal/core"
	"github.com/ogas1024/anitrace/internal/domain"
)

func (s *Server) registerFootprintRoutes(authedGroup *huma.Group, authSecurity []map[string][]string) {
	huma.Register(authedGroup, huma.Operation{
		OperationID: "list-footprints",
		Method:      http.MethodGet,
		Path:        "/api/v1/footprints",
		Summary:     "List watching footprints folded by date and work with annual summary",
		Tags:        []string{"Footprints"},
		Security:    authSecurity,
	}, s.handleListFootprints)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "create-footprint",
		Method:      http.MethodPost,
		Path:        "/api/v1/footprints",
		Summary:     "Manually record a work completion footprint",
		Tags:        []string{"Footprints"},
		Security:    authSecurity,
	}, s.handleCreateFootprint)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "update-footprint-date",
		Method:      http.MethodPatch,
		Path:        "/api/v1/footprints/{id}",
		Summary:     "Update the occurred_date of a footprint",
		Tags:        []string{"Footprints"},
		Security:    authSecurity,
	}, s.handleUpdateFootprintDate)

	huma.Register(authedGroup, huma.Operation{
		OperationID: "delete-footprint",
		Method:      http.MethodDelete,
		Path:        "/api/v1/footprints/{id}",
		Summary:     "Delete a footprint",
		Tags:        []string{"Footprints"},
		Security:    authSecurity,
	}, s.handleDeleteFootprint)
}

type ListFootprintsInput struct {
	Year   int    `query:"year" minimum:"0" maximum:"2999"`
	Month  int    `query:"month" minimum:"0" maximum:"12"`
	WorkID string `query:"work_id"`
}

type FootprintTimelineOutput struct {
	Body domain.FootprintTimeline
}

func (s *Server) handleListFootprints(ctx context.Context, in *ListFootprintsInput) (*FootprintTimelineOutput, error) {
	timeline, err := s.deps.Footprints.ListTimeline(ctx, core.FootprintFilter{
		Year:   in.Year,
		Month:  in.Month,
		WorkID: in.WorkID,
	})
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &FootprintTimelineOutput{Body: timeline}, nil
}

type CreateFootprintInput struct {
	Body struct {
		WorkID       string `json:"work_id" minLength:"1"`
		OccurredDate string `json:"occurred_date" pattern:"^\\d{4}-\\d{2}-\\d{2}$"`
	}
}

type FootprintOutput struct {
	Body domain.Footprint
}

func (s *Server) handleCreateFootprint(ctx context.Context, in *CreateFootprintInput) (*FootprintOutput, error) {
	principal, _ := principalFromContext(ctx)
	fp, err := s.deps.Footprints.CreateManualCompletion(ctx, principal, in.Body.WorkID, in.Body.OccurredDate)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &FootprintOutput{Body: fp}, nil
}

type UpdateFootprintDateInput struct {
	ID   string `path:"id"`
	Body struct {
		OccurredDate string `json:"occurred_date" pattern:"^\\d{4}-\\d{2}-\\d{2}$"`
	}
}

func (s *Server) handleUpdateFootprintDate(ctx context.Context, in *UpdateFootprintDateInput) (*FootprintOutput, error) {
	principal, _ := principalFromContext(ctx)
	fp, err := s.deps.Footprints.UpdateDate(ctx, principal, in.ID, in.Body.OccurredDate)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &FootprintOutput{Body: fp}, nil
}

type DeleteFootprintInput struct {
	ID string `path:"id"`
}

func (s *Server) handleDeleteFootprint(ctx context.Context, in *DeleteFootprintInput) (*OKOutput, error) {
	principal, _ := principalFromContext(ctx)
	if err := s.deps.Footprints.Delete(ctx, principal, in.ID); err != nil {
		return nil, mapDomainError(err)
	}
	out := &OKOutput{}
	out.Body.OK = true
	return out, nil
}
