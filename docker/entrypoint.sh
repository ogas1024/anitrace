#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ "$(id -u)" -eq 0 ]]; then
  echo "AniTrace requires a non-root UID." >&2
  exit 1
fi
if [[ "$#" -eq 0 ]]; then
  python -m app.cli prepare
  exec uvicorn app.server:create_server --factory --host 0.0.0.0 --port 8000 \
    --workers 1 --no-proxy-headers --no-access-log
fi
exec "$@"
