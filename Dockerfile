# syntax=docker/dockerfile:1

# --- frontend build ---
FROM node:22-bookworm-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci || npm install
COPY frontend/ ./
RUN npm run build

# --- runtime ---
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY issue_fix_bot ./issue_fix_bot
COPY .github ./.github
COPY deploy ./deploy
COPY --from=frontend /frontend/dist ./frontend/dist

RUN uv sync --frozen --no-dev \
    && uv pip install --python /app/.venv/bin/python "redis>=5,<6"

ENV PYTHONUNBUFFERED=1 \
    ISSUE_FIX_BOT_PLATFORM_ENABLED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN mkdir -p /app/.issue-fix-bot /app/secrets

EXPOSE 8788
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8788/health || exit 1

CMD ["python", "-m", "issue_fix_bot", "console", "serve", \
     "--host", "0.0.0.0", "--port", "8788", "--repo-root", "/app"]
