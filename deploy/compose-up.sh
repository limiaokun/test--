#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  cp deploy/compose.env.example .env
  echo "Created .env from deploy/compose.env.example — edit secrets before production use."
fi
mkdir -p secrets backups
docker compose up -d --build "$@"
docker compose ps
curl -fsS "http://127.0.0.1:${IFB_HTTP_PORT:-8788}/health" || true
echo
