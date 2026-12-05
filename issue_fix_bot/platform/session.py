from __future__ import annotations

import hashlib
import hmac
from http.cookies import SimpleCookie
from urllib.parse import quote

from issue_fix_bot.platform.config import PlatformSettings


def sign_session_id(session_id: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), session_id.encode("utf-8"), hashlib.sha256)
    return f"{session_id}.{digest.hexdigest()}"


def verify_signed_session(value: str, secret: str) -> str | None:
    if "." not in value:
        return None
    session_id, signature = value.rsplit(".", 1)
    expected = hmac.new(
        secret.encode("utf-8"), session_id.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    return session_id


def parse_cookie_header(cookie_header: str | None) -> dict[str, str]:
    if not cookie_header:
        return {}
    jar = SimpleCookie()
    try:
        jar.load(cookie_header)
    except Exception:  # noqa: BLE001 - malformed cookies ignored
        return {}
    return {key: morsel.value for key, morsel in jar.items()}


def session_id_from_headers(
    headers: dict[str, str],
    settings: PlatformSettings,
) -> str | None:
    lower = {k.lower(): v for k, v in headers.items()}
    cookies = parse_cookie_header(lower.get("cookie"))
    raw = cookies.get(settings.session_cookie_name)
    if not raw:
        return None
    return verify_signed_session(raw, settings.session_secret)


def build_set_cookie(
    *,
    settings: PlatformSettings,
    session_id: str,
    max_age_seconds: int,
) -> str:
    signed = sign_session_id(session_id, settings.session_secret)
    parts = [
        f"{settings.session_cookie_name}={quote(signed, safe='')}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        f"Max-Age={max_age_seconds}",
    ]
    if settings.public_base_url.startswith("https://"):
        parts.append("Secure")
    return "; ".join(parts)


def build_clear_cookie(*, settings: PlatformSettings) -> str:
    parts = [
        f"{settings.session_cookie_name}=",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        "Max-Age=0",
    ]
    if settings.public_base_url.startswith("https://"):
        parts.append("Secure")
    return "; ".join(parts)
