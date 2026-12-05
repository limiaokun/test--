"""OBS-001: unified correlation / request IDs for platform requests."""

from __future__ import annotations

import re
import secrets
from contextvars import ContextVar, Token

_CORRELATION_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,128}$")
_current: ContextVar[str | None] = ContextVar("issue_fix_bot_correlation_id", default=None)


def new_correlation_id() -> str:
    return f"corr_{secrets.token_hex(12)}"


def normalize_correlation_id(raw: str | None) -> str | None:
    if not raw:
        return None
    value = raw.strip()
    if not value:
        return None
    # Allow comma-separated inbound proxies; take the first.
    value = value.split(",", 1)[0].strip()
    if not _CORRELATION_RE.match(value):
        return None
    return value


def resolve_correlation_id(headers: dict[str, str] | None = None) -> str:
    source = headers or {}
    lowered = {str(k).lower(): str(v) for k, v in source.items()}
    for key in ("x-correlation-id", "x-request-id", "x-trace-id"):
        found = normalize_correlation_id(lowered.get(key))
        if found:
            return found
    return new_correlation_id()


def set_correlation_id(correlation_id: str) -> Token:
    return _current.set(correlation_id)


def reset_correlation_id(token: Token) -> None:
    _current.reset(token)


def get_correlation_id() -> str | None:
    return _current.get()
