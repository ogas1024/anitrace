# AniTrace Agent Guide

## References

- [GLOSSARY.md](./GLOSSARY.md) — Domain glossary (Work, CollectionStatus, Episode, Footprint, ResourceNote, ResourceTags, EmbyItem, MediaBinding, MediaStatus, Job, OutboundProxy, APIToken).
- [docs/requirements.md](./docs/requirements.md) — Product decisions (D1–D13), 4-page scope, guardrails, and acceptance cases (A01–A10).
- [docs/architecture.md](./docs/architecture.md) — Single-binary Go + SQLite + React SPA architecture, schema (`0001_init.sql`), OpenAPI 3.1 contract, CLI/MCP, and CI/CD pipelines.
- [docs/plan.md](./docs/plan.md) — Staged milestone/refactor plan (S1–S6).
- [docs/README.md](./docs/README.md) — Full documentation index.
- [docs/reference/resource-tags.md](./docs/reference/resource-tags.md) — Resource page fetch and 8-tag parsing contract.
- [docs/guides/media-linking.md](./docs/guides/media-linking.md) — Media auto-linking investigation rules.

## Product & Architecture Invariants

- **Core vs. auxiliary**: AniTrace is a personal Bangumi frontend first; watching history (`footprints`) must work completely without Emby. Keep scope focused (no social features, video player, downloader, or generic orchestration).
- **Security & isolation**: Single admin account (HttpOnly Cookie Session + same-origin check) and scoped Bearer API Tokens (`read_only` / `read_write`). Single `ANITRACE_SECRET_KEY` encrypts all third-party credentials and outbound proxy URLs via AES-256-GCM. Never commit or echo `.env`, tokens, or secrets; route credentialed external calls strictly through the Go backend; never return fake success or empty results on failure.
- **Bangumi & Emby boundaries**: Use official public Bangumi `/v0` with developer UA. Subject writes send `type` only (never overwrite rating, tags, comment, or privacy); episode updates use the dedicated endpoint; local SQLite updates optimistically in one transaction and enqueues `bangumi_write` into the persistent Worker Queue. Emby sync is strictly read-only and never writes back to Emby; `UserData.Played == true` only (baseline on first enable, never auto-complete whole work on final episode).
- **Media linking & source parsing**: Never add per-title or per-ID special cases for media linking. Fetch supported resource pages (`dmhy`, `Mikan`, `Nyaa`) single-page only (no redirects or crawling); parsing yields draft suggestions only and saving never overwrites manual edits.
- **Schema & migrations**: Embedded `goose` migrations under `internal/store/migrations/` with automatic pre-migration `VACUUM INTO` snapshot backups in `store.Open`. SQL queries live in `internal/store/queries/` and generate Go code via `sqlc`.
- **Single contract source of truth**: Go Huma v2 exports `openapi/openapi.json` (`mise run openapi`), and `web/src/api/generated/` is generated via `openapi-typescript` (`mise run web-gen`). CI enforces zero drift on `sqlcgen`, `openapi.json`, and `web/src/api/generated/`.
- **Toolchain**: Use `mise` (`mise.toml`) for local and CI commands (`mise run check`). Go (`cmd/`, `internal/`, `sqlc`, `golangci-lint`) + React/Vite/Tailwind v4 (`web/`, `pnpm`). Ignore `.recovery/`.

## Workflow

- **User communication language**: Always converse, discuss, and deliver status or handoff reports to the user in **Simplified Chinese (简体中文)**—even when the user opens a session with a bare English slash command like `/iterate`, `/feedback`, `/parallel`, or `/run-plan` (code, identifiers, comments, commits, PRs, and issues may remain in English).
- **Feedback & issue grooming**: Follow [.agents/skills/feedback/SKILL.md](./.agents/skills/feedback/SKILL.md) when the user shares bugs, UI polish, feature ideas, or refactor thoughts — verify against code, challenge assumptions critically, deduplicate against open issues, and file clean GitHub Issues without editing code.
- **Iterative delivery**: Follow [.agents/skills/iterate/SKILL.md](./.agents/skills/iterate/SKILL.md) for day-to-day improvement rounds — autonomously claim open issues with `in-progress`, work inside an isolated `.worktrees/<slug>` git worktree, pack one cohesive session-sized batch, ship via PR + rebase/CI + squash-merge, clean up the worktree/branch/label, and tag a release when runtime code changes.
- **Multi-slice plans**: Follow [.agents/skills/run-plan/SKILL.md](./.agents/skills/run-plan/SKILL.md) when `docs/plan.md` holds an active multi-session milestone or refactor DAG.
- Handle all Git and GitHub operations (`git`, `gh`, PR creation, CI verification, squash-merge, release tagging, local `main` sync) autonomously; never ask the user to click GitHub UI buttons.
- Sync affected docs in the same PR whenever user-facing behavior or contracts change so repo docs never drift from reality.
