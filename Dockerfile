# syntax=docker/dockerfile:1

FROM --platform=$BUILDPLATFORM node:24.14.0-bookworm-slim@sha256:d8e448a56fc63242f70026718378bd4b00f8c82e78d20eefb199224a4d8e33d8 AS web
WORKDIR /build
RUN corepack enable && corepack prepare pnpm@10.32.1 --activate
COPY web/package.json web/pnpm-lock.yaml ./
RUN --mount=type=cache,id=anitrace-pnpm,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

FROM --platform=$BUILDPLATFORM golang:1.27.5-bookworm AS builder
ARG TARGETOS=linux
ARG TARGETARCH=amd64
ARG VERSION=0.7.0
WORKDIR /src
COPY go.mod go.sum ./
RUN --mount=type=cache,id=anitrace-gomod,target=/go/pkg/mod go mod download
COPY cmd ./cmd
COPY internal ./internal
COPY --from=web /build/dist ./internal/transport/httpapi/webdist/dist
RUN --mount=type=cache,id=anitrace-gomod,target=/go/pkg/mod \
    --mount=type=cache,id=anitrace-gobuild,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS="${TARGETOS}" GOARCH="${TARGETARCH}" \
    go build -trimpath -ldflags="-s -w -X main.version=${VERSION}" -o /out/anitrace ./cmd/anitrace
RUN mkdir -p /empty-data

FROM gcr.io/distroless/static-debian12:nonroot AS runtime
ARG VERSION=0.7.0
ARG REVISION=unknown
ARG SOURCE=https://github.com/ogas1024/anitrace
LABEL org.opencontainers.image.title="AniTrace" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.source="${SOURCE}"
ENV ANITRACE_ADDR=":18080" \
    ANITRACE_DB_PATH="/data/anitrace.db" \
    ANITRACE_SECURE_COOKIE="true" \
    ANITRACE_TRUST_PROXY="true"
COPY --from=builder --chown=10001:10001 /empty-data /data
COPY --from=builder /out/anitrace /usr/local/bin/anitrace
USER 10001:10001
WORKDIR /data
EXPOSE 18080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["/usr/local/bin/anitrace", "healthcheck"]
ENTRYPOINT ["/usr/local/bin/anitrace"]
CMD ["serve"]
