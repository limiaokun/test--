#!/usr/bin/env bash
# REL-023: backup platform data (bare-metal or compose volume).
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/issue-fix-bot}"
OUT_DIR="${OUT_DIR:-$APP_DIR/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT_DIR"

if [[ "${COMPOSE:-0}" == "1" ]]; then
  PROJECT="${COMPOSE_PROJECT_NAME:-$(basename "$(pwd)")}"
  VOL="${COMPOSE_DATA_VOLUME:-${PROJECT}_ifb_data}"
  OUT="$OUT_DIR/ifb-volume-$STAMP.tgz"
  docker run --rm -v "$VOL":/data -v "$OUT_DIR":/out alpine \
    tar -czf "/out/ifb-volume-$STAMP.tgz" -C /data .
  echo "Wrote $OUT"
  ls -lh "$OUT"
  exit 0
fi

if [[ ! -d "$APP_DIR/.issue-fix-bot" ]]; then
  echo "missing $APP_DIR/.issue-fix-bot" >&2
  exit 1
fi

ARCHIVE="$OUT_DIR/ifb-backup-$STAMP.tgz"
INCLUDE=(.issue-fix-bot)
[[ -d "$APP_DIR/secrets" ]] && INCLUDE+=(secrets)
[[ -f "$APP_DIR/.env" ]] && INCLUDE+=(.env)
tar -czf "$ARCHIVE" -C "$APP_DIR" "${INCLUDE[@]}"
echo "Wrote $ARCHIVE"
ls -lh "$ARCHIVE"
