from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from issue_fix_bot.platform.db import default_db_path


@dataclass(frozen=True)
class PlatformSettings:
    enabled: bool
    db_path: Path
    public_base_url: str
    oauth_client_id: str | None
    oauth_client_secret: str | None
    oauth_redirect_uri: str | None
    session_secret: str
    session_cookie_name: str
    session_ttl_hours: int
    github_app_slug: str | None
    github_app_id: str | None
    config_secret: str

    @property
    def oauth_configured(self) -> bool:
        return bool(self.oauth_client_id and self.oauth_client_secret)


def load_platform_settings(
    *,
    repo_root: Path,
    env: dict[str, str] | None = None,
) -> PlatformSettings:
    source = os.environ if env is None else env
    db_raw = (source.get("ISSUE_FIX_BOT_PLATFORM_DB") or "").strip()
    db_path = Path(db_raw) if db_raw else default_db_path(repo_root)
    public = (
        source.get("ISSUE_FIX_BOT_PUBLIC_BASE_URL") or "http://127.0.0.1:8788"
    ).rstrip("/")
    client_id = (source.get("ISSUE_FIX_BOT_OAUTH_CLIENT_ID") or "").strip() or None
    client_secret = (source.get("ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET") or "").strip() or None
    redirect = (source.get("ISSUE_FIX_BOT_OAUTH_REDIRECT_URI") or "").strip() or None
    if redirect is None and client_id:
        redirect = f"{public}/api/auth/callback"
    session_secret = (
        source.get("ISSUE_FIX_BOT_SESSION_SECRET") or "dev-insecure-session-secret"
    ).strip()
    from issue_fix_bot.platform.secrets import resolve_config_secret

    config_secret = resolve_config_secret(session_secret=session_secret, env=dict(source))
    enabled_raw = (source.get("ISSUE_FIX_BOT_PLATFORM_ENABLED") or "1").strip().lower()
    enabled = enabled_raw not in {"0", "false", "no", "off"}
    return PlatformSettings(
        enabled=enabled,
        db_path=db_path,
        public_base_url=public,
        oauth_client_id=client_id,
        oauth_client_secret=client_secret,
        oauth_redirect_uri=redirect,
        session_secret=session_secret,
        session_cookie_name="ifb_session",
        session_ttl_hours=int(source.get("ISSUE_FIX_BOT_SESSION_TTL_HOURS") or "168"),
        github_app_slug=(source.get("ISSUE_FIX_BOT_APP_SLUG") or "").strip() or None,
        github_app_id=(
            source.get("ISSUE_FIX_BOT_APP_ID") or source.get("GITHUB_APP_ID") or ""
        ).strip()
        or None,
        config_secret=config_secret,
    )
