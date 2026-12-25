# AniTrace Copilot Instructions

Follow [AGENTS.md](../AGENTS.md) as the single source of truth for agent conventions in this repository.

Key invariants:
- AniTrace is a personal Bangumi frontend first; watching history must work completely without Emby.
- Never commit secrets, personal data, cookies, or `.env` files to this public repository.
- Never add per-title or per-ID special cases for media linking (follow [docs/guides/media-linking.md](../docs/guides/media-linking.md)).
- Run `mise run check` after changes and keep affected docs in sync.
