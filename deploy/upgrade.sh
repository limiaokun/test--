#!/usr/bin/env bash
# REL-024: backup → reinstall deps → migrate → restart → health.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/issue-fix-bot}"
cd "$APP_DIR"

echo "==> backup"
bash "$APP_DIR/deploy/backup.sh"

echo "==> install / sync deps"
bash "$APP_DIR/deploy/install.sh"

VENV_PY="$APP_DIR/.venv/bin/python"
echo "==> db migrate (with sqlite backup)"
"$VENV_PY" -m issue_fix_bot db migrate --repo-root "$APP_DIR" --backup
"$VENV_PY" -m issue_fix_bot db status --repo-root "$APP_DIR"

echo "==> restart"
systemctl restart issue-fix-bot
sleep 5

echo "==> health"
systemctl is-active issue-fix-bot
curl -fsS http://127.0.0.1:8788/health
echo
"$VENV_PY" -m issue_fix_bot doctor --repo-root "$APP_DIR" --skip-redis || true
echo "Upgrade finished. See deploy/UPGRADE.md"
