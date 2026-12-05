"""REL-025: health / readiness payload for console and probes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from issue_fix_bot import __version__
from issue_fix_bot.platform.config import PlatformSettings
from issue_fix_bot.platform.store import PlatformStore


@dataclass(frozen=True)
class HealthReport:
    ok: bool
    status: str  # ready | degraded | not_ready
    http_status: int
    payload: dict[str, Any]


def build_health_report(
    *,
    settings: PlatformSettings | None,
    store: PlatformStore | None,
    repo_root: Path | None = None,
    deep: bool = False,
) -> HealthReport:
    checks: dict[str, Any] = {
        "process": True,
        "version": __version__,
    }
    blocking = False
    warnings = False

    if settings is None or store is None:
        # Bare console / platform disabled: process liveness only.
        checks["platform"] = {"ok": True, "enabled": False}
    else:
        checks["platform"] = {"ok": True, "enabled": True}
        # database
        try:
            with store.db.connect() as conn:
                conn.execute("SELECT 1").fetchone()
            checks["database"] = {"ok": True, "path": str(settings.db_path)}
        except Exception as exc:  # noqa: BLE001
            checks["database"] = {"ok": False, "detail": str(exc)}
            blocking = True

        # schema
        try:
            from issue_fix_bot.platform.migrate import migration_status

            mig = migration_status(settings.db_path)
            checks["schema"] = {
                "ok": mig.up_to_date,
                "current": mig.current,
                "head": mig.head,
                "pending": mig.pending,
            }
            if not mig.up_to_date:
                warnings = True
        except Exception as exc:  # noqa: BLE001
            checks["schema"] = {"ok": False, "detail": str(exc)}
            warnings = True

        checks["oauth"] = {"ok": settings.oauth_configured}
        if not settings.oauth_configured:
            warnings = True

        try:
            user_count = store.count_users()
            checks["admin"] = {
                "ok": user_count > 0,
                "initialized": user_count > 0,
                "user_count": user_count,
            }
            if user_count == 0:
                warnings = True
        except Exception as exc:  # noqa: BLE001
            checks["admin"] = {"ok": False, "detail": str(exc)}
            warnings = True

        if deep:
            from issue_fix_bot.platform.setup_check import collect_setup_status

            setup = collect_setup_status(
                settings=settings,
                store=store,
                repo_root=repo_root,
                check_redis=True,
            )
            checks["setup"] = {
                "ok": setup.ready,
                "ready": setup.ready,
                "admin_initialized": setup.admin_initialized,
                "errors": [
                    c.id for c in setup.checks if not c.ok and c.level == "error"
                ],
            }
            if not setup.ready:
                blocking = True

    if blocking:
        status = "not_ready"
        http_status = 503
        ok = False
    elif warnings:
        status = "degraded"
        http_status = 200
        ok = True
    else:
        status = "ready"
        http_status = 200
        ok = True

    admin = checks.get("admin") if isinstance(checks.get("admin"), dict) else {}
    oauth = checks.get("oauth") if isinstance(checks.get("oauth"), dict) else {}
    payload: dict[str, Any] = {
        "ok": ok,
        "status": status,
        "version": __version__,
        "checks": checks,
        "setup_ready": (not blocking) and bool(oauth.get("ok")),
        "admin_initialized": bool(admin.get("initialized")),
    }
    return HealthReport(
        ok=ok, status=status, http_status=http_status, payload=payload
    )
