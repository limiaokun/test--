"""Platform bootstrap helpers (kept free of HTTP/queue imports to avoid cycles)."""

from __future__ import annotations

from issue_fix_bot.platform.config import PlatformSettings, load_platform_settings
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.store import PlatformStore


def create_platform(
    *,
    repo_root,
    env: dict[str, str] | None = None,
) -> tuple[PlatformSettings, PlatformStore] | tuple[None, None]:
    settings = load_platform_settings(repo_root=repo_root, env=env)
    if not settings.enabled:
        return None, None
    db = PlatformDB(settings.db_path)
    return settings, PlatformStore(db)
