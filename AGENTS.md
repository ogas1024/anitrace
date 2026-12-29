# AniTrace Agent Guide

## References

- [GLOSSARY.md](./GLOSSARY.md) — v0.7 Go refactor domain glossary (Work, CollectionStatus, Episode, Footprint, ResourceNote, EmbyItem, MediaBinding, MediaStatus, Job, OutboundProxy, APIToken).
- [docs/requirements.md](./docs/requirements.md) & [docs/architecture.md](./docs/architecture.md) — v0.7 Go refactor product decisions (D1–D13), architecture, SQLite schema, and acceptance cases (A01–A10).
- [docs/plan.md](./docs/plan.md) — Active multi-session milestone or refactor slices (S1–S6); consult when running staged plans.
- [docs/README.md](./docs/README.md) — Legacy documentation map for v0.6 product specs, API/export contracts, UI, and operations.
- [docs/product/overview.md](./docs/product/overview.md) & [docs/product/watching-history.md](./docs/product/watching-history.md) — Product scope, watching history semantics, and core vs. Emby boundaries; consult when scoping work or changing user-facing behavior.
- [docs/reference/architecture.md](./docs/reference/architecture.md) & [docs/reference/api.md](./docs/reference/api.md) — Architecture, data ownership, API semantics, and export v2 contracts; consult before changing backend modules, migrations, or contracts.
- [docs/reference/ui.md](./docs/reference/ui.md) — shadcn/ui + Tailwind v4, shared controls, `Icon.tsx`/Lucide, the 4 user-specified nav glyphs, and reduced-motion rules; consult before editing `frontend/`.
- [docs/reference/integrations.md](./docs/reference/integrations.md) & [docs/guides/media-linking.md](./docs/guides/media-linking.md) — Bangumi/Emby protocols and media auto-linking investigation flow; consult when touching integrations or media matching.
- [docs/reference/resource-tags.md](./docs/reference/resource-tags.md) — Resource page fetch and draft tag parsing contract; consult when changing source parsing or resource notes.
- `docs/plan.md` — Active multi-session milestone or refactor slices (when present); consult when running staged plans.

## Product & Architecture Invariants

- **Core vs. auxiliary**: AniTrace is a personal Bangumi frontend first; watching history must work completely without Emby. Keep scope focused (no social features, video player, downloader, or generic orchestration).
- **Security & isolation**: Formal app uses session/CSRF or Agent Bearer; keep demo database and entry isolated. Never commit or echo `.env`, tokens, or secrets; route credentialed external calls strictly through the backend; never return fake success, empty results, or demo data on failure.
- **Bangumi & Emby boundaries**: Use official public Bangumi `/v0` with developer UA (max 50 items per collection page). Subject edits send `type` only (never overwrite rating, tags, comment, or privacy); episode updates use the dedicated endpoint; rewatching preserves watched episodes; verify ambiguous writes read-only rather than retrying blindly. Emby unknown/unlinked/stale is not "unowned"; official sync never infers watch dates; whole-work completion requires user confirmation.
- **Media linking & source parsing**: Never add per-title or per-ID special cases for media linking—follow [docs/guides/media-linking.md](./docs/guides/media-linking.md). Fetch supported resource pages single-page only (no redirect-following or crawling); parsing yields draft suggestions only and saving never overwrites manual edits.
- **Schema & refactor freedom**: Full-stack refactoring is welcome as long as user data preservation and migration are explicit. Use forward-only Alembic migrations (`backend/migrations/`); container startup (`docker/entrypoint.sh`) backs up and migrates automatically.
- **Toolchain**: Use `mise` (`mise.toml`) for local and CI commands (`mise run check`); Go (`cmd/`, `internal/`, `sqlc`, `golangci-lint`) runs alongside legacy Python (`uv`) and frontend (`pnpm`) during the v0.7 migration until S6 cutover. Ignore `.recovery/`.

## Workflow

- **User communication language**: Always converse, discuss, and deliver status or handoff reports to the user in **Simplified Chinese (简体中文)**—even when the user opens a session with a bare English slash command like `/iterate`, `/feedback`, `/parallel`, or `/run-plan` (code, identifiers, comments, commits, PRs, and issues may remain in English).
- **Feedback & issue grooming**: Follow [.agents/skills/feedback/SKILL.md](./.agents/skills/feedback/SKILL.md) when the user shares bugs, UI polish, feature ideas, or refactor thoughts — verify against code, challenge assumptions critically, deduplicate against open issues, and file clean GitHub Issues without editing code.
- **Iterative delivery**: Follow [.agents/skills/iterate/SKILL.md](./.agents/skills/iterate/SKILL.md) for day-to-day improvement rounds — autonomously claim open issues with `in-progress`, work inside an isolated `.worktrees/<slug>` git worktree, pack one cohesive session-sized batch, ship via PR + rebase/CI + squash-merge, clean up the worktree/branch/label, and tag a release when runtime code changes (hold tags only when manual Ten0 prep is required). For single-window parallel batches, the user invokes `/parallel` ([.agents/skills/parallel/SKILL.md](./.agents/skills/parallel/SKILL.md)).
- **Multi-slice plans**: Follow [.agents/skills/run-plan/SKILL.md](./.agents/skills/run-plan/SKILL.md) when `docs/plan.md` holds an active multi-session milestone or refactor DAG.
- Handle all Git and GitHub operations (`git`, `gh`, PR creation, CI verification, squash-merge, release tagging, local `main` sync) autonomously; never ask the user to click GitHub UI buttons.
- Sync affected docs under `docs/product/` and `docs/reference/` in the same PR whenever user-facing behavior or contracts change so repo docs never drift from reality.
