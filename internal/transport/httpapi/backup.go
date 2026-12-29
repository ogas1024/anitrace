package httpapi

import (
	"context"
	"net/http"

	"github.com/danielgtaylor/huma/v2"

	"github.com/ogas1024/anitrace/internal/domain"
)

func (s *Server) registerBackupRoutes(authedGroup *huma.Group, authSecurity, sessionSecurity []map[string][]string) {
	huma.Register(authedGroup, huma.Operation{
		OperationID: "export-backup",
		Method:      http.MethodGet,
		Path:        "/api/v1/backup/export",
		Summary:     "Export full versioned JSON backup (works, episodes, resource notes, media bindings, footprints; excludes all credentials/tokens/sessions)",
		Tags:        []string{"Backup"},
		Security:    authSecurity,
	}, s.handleExportBackup)

	huma.Register(authedGroup, huma.Operation{
		OperationID:  "restore-backup",
		Method:       http.MethodPost,
		Path:         "/api/v1/backup/restore",
		Summary:      "Restore a versioned JSON backup into an empty database (admin session only)",
		Tags:         []string{"Backup"},
		Security:     sessionSecurity,
		MaxBodyBytes: 64 * 1024 * 1024, // 64 MiB for large libraries
	}, s.handleRestoreBackup)
}

type ExportBackupOutput struct {
	Body domain.BackupDocument
}

func (s *Server) handleExportBackup(ctx context.Context, _ *struct{}) (*ExportBackupOutput, error) {
	doc, err := s.deps.Backup.Export(ctx)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &ExportBackupOutput{Body: doc}, nil
}

type RestoreBackupInput struct {
	Body domain.BackupDocument
}

type RestoreBackupOutput struct {
	Body domain.BackupRestoreSummary
}

func (s *Server) handleRestoreBackup(ctx context.Context, in *RestoreBackupInput) (*RestoreBackupOutput, error) {
	principal, _ := principalFromContext(ctx)
	summary, err := s.deps.Backup.Restore(ctx, principal, in.Body)
	if err != nil {
		return nil, mapDomainError(err)
	}
	return &RestoreBackupOutput{Body: summary}, nil
}
