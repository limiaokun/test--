#!/usr/bin/env bash
# Run on the server as root after code is at /opt/issue-fix-bot
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/issue-fix-bot}"
APP_USER="${APP_USER:-www}"
APP_GROUP="${APP_GROUP:-www}"

cd "$APP_DIR"

if ! id "$APP_USER" &>/dev/null; then
  useradd -r -m -d "$APP_DIR" -s /sbin/nologin "$APP_USER" || true
fi

# Install uv (manages a modern Python on Alibaba/CentOS where system python is old)
export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"
# Shared install dir so service user (www) can execute the interpreter
export UV_PYTHON_INSTALL_DIR="${UV_PYTHON_INSTALL_DIR:-/opt/uv-python}"
mkdir -p "$UV_PYTHON_INSTALL_DIR"
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
uv --version

# Project Python + deps (uv.lock preferred)
uv python install 3.12
chmod -R a+rX "$UV_PYTHON_INSTALL_DIR"
if [[ -f uv.lock ]]; then
  uv sync --frozen --no-dev
else
  uv sync --no-dev
fi


VENV_PY="$APP_DIR/.venv/bin/python"
"$VENV_PY" -V
"$VENV_PY" -c "import issue_fix_bot; print('issue_fix_bot ok')"

mkdir -p .issue-fix-bot secrets
if [[ ! -f .env ]]; then
  if [[ -f deploy/env.production.example ]]; then
    cp deploy/env.production.example .env
  else
    touch .env
  fi
  echo "Created $APP_DIR/.env — fill secrets before starting."
fi

# Rewrite systemd ExecStart to the uv venv
if [[ -f deploy/issue-fix-bot.service ]]; then
  sed "s|/opt/issue-fix-bot/.venv/bin/python|$VENV_PY|g" \
    deploy/issue-fix-bot.service > /etc/systemd/system/issue-fix-bot.service
  systemctl daemon-reload
  systemctl enable issue-fix-bot.service
  echo "systemd console unit installed."
fi

# Optional local queue worker (2G BT hosts often skip this and rely on GHA).
if [[ -f deploy/issue-fix-bot-worker.service ]]; then
  sed "s|/opt/issue-fix-bot/.venv/bin/python|$VENV_PY|g" \
    deploy/issue-fix-bot-worker.service > /etc/systemd/system/issue-fix-bot-worker.service
  systemctl daemon-reload
  if [[ "${INSTALL_WORKER:-0}" == "1" ]]; then
    systemctl enable --now issue-fix-bot-worker.service
    echo "systemd worker unit installed and started (INSTALL_WORKER=1)."
  else
    echo "systemd worker unit installed (disabled). Enable with:"
    echo "  systemctl enable --now issue-fix-bot-worker"
  fi
fi

chown -R "$APP_USER:$APP_GROUP" "$APP_DIR"
chmod 600 .env || true

echo "Install OK. Next:"
echo "  1) edit $APP_DIR/.env"
echo "  2) $VENV_PY -m issue_fix_bot doctor --repo-root $APP_DIR"
echo "  3) systemctl restart issue-fix-bot"
echo "  4) curl -sS http://127.0.0.1:8788/health && curl -sS http://127.0.0.1:8788/api/setup/status"
echo "  5) optional local queue: INSTALL_WORKER=1 bash deploy/install.sh  # or systemctl enable --now issue-fix-bot-worker"
echo "See deploy/INIT.md for first-boot admin bootstrap."
