# syntax=docker/dockerfile:1
FROM node:24.14.0-bookworm-slim@sha256:d8e448a56fc63242f70026718378bd4b00f8c82e78d20eefb199224a4d8e33d8 AS frontend
WORKDIR /build
RUN corepack enable && corepack prepare pnpm@10.32.1 --activate
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN --mount=type=cache,id=anitrace-pnpm,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

FROM ghcr.io/astral-sh/uv:0.10.9@sha256:10902f58a1606787602f303954cea099626a4adb02acbac4c69920fe9d278f82 AS uv
FROM python:3.13.12-slim-bookworm@sha256:a58daefb915e1e03ad48f3ca4df8832065412c5c35cacb9d39f4229184de12b6 AS backend
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app/backend
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,id=anitrace-uv,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project

FROM python:3.13.12-slim-bookworm@sha256:a58daefb915e1e03ad48f3ca4df8832065412c5c35cacb9d39f4229184de12b6 AS runtime
ARG VERSION=0.1.0
ARG REVISION=unknown
ARG SOURCE=https://github.com/ogas1024/anitrace
LABEL org.opencontainers.image.title="AniTrace" org.opencontainers.image.version="${VERSION}" \
    org.opencontainers.image.revision="${REVISION}" org.opencontainers.image.source="${SOURCE}"
ENV PATH="/app/backend/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    ANITRACE_ENV=production ANITRACE_DATA_DIR=/data
RUN groupadd --gid 10001 anitrace && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin anitrace \
    && mkdir /data && chown 10001:10001 /data
WORKDIR /app/backend
COPY --from=backend /app/backend/.venv ./.venv
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY docs/contracts/export-v1.schema.json /app/docs/contracts/export-v1.schema.json
COPY docs/contracts/export-v2.schema.json /app/docs/contracts/export-v2.schema.json
COPY --from=frontend /build/dist /app/static
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/anitrace-entrypoint
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3).close()"]
ENTRYPOINT ["/usr/local/bin/anitrace-entrypoint"]
