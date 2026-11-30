FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY issue_fix_bot ./issue_fix_bot
RUN uv sync --frozen --no-dev

ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "issue_fix_bot", "--help"]
