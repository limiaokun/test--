from __future__ import annotations

import base64
import hmac
import os
import re
from dataclasses import dataclass

_OPERATOR_RE = re.compile(r"^[a-z0-9]([a-z0-9_-]{0,62}[a-z0-9])?$", re.IGNORECASE)


@dataclass(frozen=True)
class AuthDirectory:
    """Operator name -> shared secret token. Empty means auth disabled."""

    operators: dict[str, str]

    @property
    def enabled(self) -> bool:
        return bool(self.operators)

    @classmethod
    def from_token(cls, token: str, *, operator: str = "operator") -> AuthDirectory:
        cleaned = token.strip()
        if not cleaned:
            return cls({})
        return cls({operator: cleaned})

    @classmethod
    def from_env_map(
        cls,
        mapping: dict[str, str],
        *,
        env: dict[str, str] | None = None,
    ) -> AuthDirectory:
        """mapping: operator -> env var name holding the token."""
        source = os.environ if env is None else env
        operators: dict[str, str] = {}
        for name, env_name in mapping.items():
            key = name.strip()
            if not _OPERATOR_RE.fullmatch(key):
                raise ValueError(f"invalid operator id: {name!r}")
            env_key = env_name.strip()
            if not env_key or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", env_key):
                raise ValueError(f"invalid token env name for {name}: {env_name!r}")
            value = (source.get(env_key) or "").strip()
            if not value:
                raise RuntimeError(f"environment variable {env_key} is required but empty")
            operators[key.lower()] = value
        return cls(operators)


def _header(headers: dict[str, str], name: str) -> str | None:
    lower = {key.lower(): value for key, value in headers.items()}
    return lower.get(name.lower())


def _match_token(provided: str, expected: str) -> bool:
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def authenticate_request(
    headers: dict[str, str],
    auth: AuthDirectory | None,
) -> str | None:
    """
    Return operator id when authorized.

    - Auth disabled / None -> \"anonymous\"
    - Supports Authorization: Bearer <token>
    - Supports Authorization: Basic base64(operator:token)
    - Supports X-Operator-Token: <token> (matches any operator token)
    """
    if auth is None or not auth.enabled:
        return "anonymous"

    authorization = (_header(headers, "Authorization") or "").strip()
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        for name, expected in auth.operators.items():
            if _match_token(token, expected):
                return name
        return None

    if authorization.lower().startswith("basic "):
        raw = authorization[6:].strip()
        try:
            decoded = base64.b64decode(raw).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None
        if ":" not in decoded:
            return None
        username, password = decoded.split(":", 1)
        expected = auth.operators.get(username.strip().lower())
        if expected is None:
            return None
        return username.strip().lower() if _match_token(password, expected) else None

    header_token = (_header(headers, "X-Operator-Token") or "").strip()
    if header_token:
        for name, expected in auth.operators.items():
            if _match_token(header_token, expected):
                return name
    return None


def unauthorized_headers(*, realm: str = "issue-fix-bot") -> dict[str, str]:
    return {"WWW-Authenticate": f'Basic realm="{realm}"'}
