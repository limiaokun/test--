from __future__ import annotations

import json
import secrets
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from issue_fix_bot.platform.config import PlatformSettings

HttpGetter = Callable[[str, dict[str, str] | None], dict[str, Any]]
HttpPoster = Callable[[str, dict[str, Any], dict[str, str] | None], dict[str, Any]]

# github.com (token endpoint) is often slower / flaky from CN cloud vs api.github.com.
_HTTP_TIMEOUT_SECONDS = 60.0
_HTTP_RETRIES = 3


def _urlopen_with_retries(req: urllib.request.Request, *, timeout: float = _HTTP_TIMEOUT_SECONDS):
    last: BaseException | None = None
    for attempt in range(1, _HTTP_RETRIES + 1):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except (TimeoutError, socket.timeout, urllib.error.URLError, ConnectionError) as exc:
            last = exc
            if attempt >= _HTTP_RETRIES:
                break
            time.sleep(min(2.0 * attempt, 6.0))
        except urllib.error.HTTPError:
            raise
    assert last is not None
    raise last


def _default_get(url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    with _urlopen_with_retries(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _default_post(
    url: str, form: dict[str, Any], headers: dict[str, str] | None = None
) -> dict[str, Any]:
    data = urllib.parse.urlencode(form).encode("utf-8")
    merged = {"Accept": "application/json", **(headers or {})}
    req = urllib.request.Request(url, data=data, headers=merged, method="POST")
    with _urlopen_with_retries(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def new_oauth_state() -> str:
    return secrets.token_urlsafe(24)


def build_authorize_url(settings: PlatformSettings, *, state: str) -> str:
    if not settings.oauth_configured or not settings.oauth_redirect_uri:
        raise RuntimeError("GitHub OAuth is not configured")
    params = {
        "client_id": settings.oauth_client_id,
        "redirect_uri": settings.oauth_redirect_uri,
        "scope": "read:user user:email",
        "state": state,
        "allow_signup": "true",
    }
    return "https://github.com/login/oauth/authorize?" + urllib.parse.urlencode(params)


def exchange_code_for_token(
    settings: PlatformSettings,
    *,
    code: str,
    http_post: HttpPoster | None = None,
) -> str:
    if not settings.oauth_configured or not settings.oauth_redirect_uri:
        raise RuntimeError("GitHub OAuth is not configured")
    poster = http_post or _default_post
    payload = poster(
        "https://github.com/login/oauth/access_token",
        {
            "client_id": settings.oauth_client_id,
            "client_secret": settings.oauth_client_secret,
            "code": code,
            "redirect_uri": settings.oauth_redirect_uri,
        },
        {"Accept": "application/json"},
    )
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"oauth token exchange failed: {payload}")
    return str(token)


def fetch_github_user(
    access_token: str,
    *,
    http_get: HttpGetter | None = None,
) -> dict[str, Any]:
    getter = http_get or _default_get
    return getter(
        "https://api.github.com/user",
        {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "issue-fix-bot",
        },
    )


def github_app_install_url(settings: PlatformSettings) -> str | None:
    if settings.github_app_slug:
        return f"https://github.com/apps/{settings.github_app_slug}/installations/new"
    return None


def safe_oauth_error(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"GitHub HTTP {exc.code}"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "GitHub request timed out (server cannot reach github.com)"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        return f"GitHub unreachable: {reason or exc}"
    return str(exc)


def oauth_error_html(*, title: str, detail: str, retry_href: str = "/login") -> bytes:
    """Human-readable OAuth failure page (avoid raw JSON in browser)."""
    safe_title = (
        title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    safe_detail = (
        detail.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{safe_title}</title>
  <style>
    body {{ font-family: ui-sans-serif, system-ui, sans-serif; background:#0b1220; color:#e8eefc;
      display:grid; place-items:center; min-height:100vh; margin:0; }}
    .card {{ max-width:420px; padding:28px; border:1px solid #243044; border-radius:14px;
      background:#121a2b; box-shadow:0 12px 40px rgba(0,0,0,.35); }}
    h1 {{ font-size:1.15rem; margin:0 0 10px; }}
    p {{ margin:0 0 18px; line-height:1.5; color:#a9b6d3; font-size:.95rem; }}
    a.btn {{ display:inline-block; background:#2f6fed; color:#fff; text-decoration:none;
      padding:10px 14px; border-radius:10px; font-weight:600; }}
    code {{ color:#f2c14e; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>{safe_title}</h1>
    <p>{safe_detail}</p>
    <p>若服务器访问 <code>github.com</code> 不稳定，可稍后重试；<code>api.github.com</code> 可达但 token 交换仍走 github.com。</p>
    <a class="btn" href="{retry_href}">返回登录重试</a>
  </div>
</body>
</html>
"""
    return html.encode("utf-8")
