#!/usr/bin/env bash
# REL-044: restore platform data from deploy/backup.sh archive.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/issue-fix-bot}"
ARCHIVE="${1:-}"

if [[ -z "$ARCHIVE" ]]; then
  echo "usage: APP_DIR=/opt/issue-fix-bot bash deploy/restore.sh /path/to/ifb-backup-….tgz" >&2
  exit 2
fi
if [[ ! -f "$ARCHIVE" ]]; then
  echo "archive not found: $ARCHIVE" >&2
  exit 1
fi

mkdir -p "$APP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SAFETY_DIR="${SAFETY_DIR:-$APP_DIR/backups}"
mkdir -p "$SAFETY_DIR"

if [[ -d "$APP_DIR/.issue-fix-bot" ]]; then
  SAFETY="$SAFETY_DIR/ifb-pre-restore-$STAMP.tgz"
  INCLUDE=(.issue-fix-bot)
  [[ -d "$APP_DIR/secrets" ]] && INCLUDE+=(secrets)
  [[ -f "$APP_DIR/.env" ]] && INCLUDE+=(.env)
  tar -czf "$SAFETY" -C "$APP_DIR" "${INCLUDE[@]}"
  echo "Safety backup: $SAFETY"
fi

echo "Restoring $ARCHIVE → $APP_DIR"
tar -xzf "$ARCHIVE" -C "$APP_DIR"
echo "Restore done. Restart console/worker and check /health + db status."
