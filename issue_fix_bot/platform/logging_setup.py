"""REL-025: structured logging with optional file sink + correlation id."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class CorrelationFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            from issue_fix_bot.platform.correlation import get_correlation_id

            cid = get_correlation_id()
        except Exception:  # noqa: BLE001
            cid = None
        record.correlation_id = cid or "-"  # type: ignore[attr-defined]
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", "-"),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(
            fmt="%(asctime)s %(levelname)s [%(correlation_id)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )


_CONFIGURED = False


def default_log_dir(repo_root: Path) -> Path:
    return Path(repo_root).resolve() / ".issue-fix-bot" / "logs"


def configure_logging(
    *,
    repo_root: Path | None = None,
    env: dict[str, str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Configure root logging once. Safe to call from console/worker/cli."""
    global _CONFIGURED
    source = os.environ if env is None else env
    if _CONFIGURED and not force:
        return {
            "configured": True,
            "level": logging.getLevelName(logging.getLogger().level),
            "file": (source.get("ISSUE_FIX_BOT_LOG_FILE") or "").strip() or None,
        }

    level_name = (source.get("ISSUE_FIX_BOT_LOG_LEVEL") or "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    use_json = (source.get("ISSUE_FIX_BOT_LOG_JSON") or "1").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }
    log_file = (source.get("ISSUE_FIX_BOT_LOG_FILE") or "").strip()
    root = Path(repo_root).resolve() if repo_root else Path.cwd()
    if not log_file:
        # Default file sink for self-host collectability; still mirrors to stderr.
        log_file = str(default_log_dir(root) / "issue-fix-bot.log")

    formatter: logging.Formatter = JsonFormatter() if use_json else TextFormatter()
    filt = CorrelationFilter()

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(level)

    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(formatter)
    stream.addFilter(filt)
    root_logger.addHandler(stream)

    file_path: str | None = None
    try:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(path, encoding="utf-8")
        fh.setFormatter(formatter)
        fh.addFilter(filt)
        root_logger.addHandler(fh)
        file_path = str(path)
    except OSError as exc:
        root_logger.warning("log file unavailable (%s): %s", log_file, exc)

    # Keep console HTTP access lines quieter unless DEBUG.
    logging.getLogger("issue_fix_bot.console").setLevel(level)

    _CONFIGURED = True
    return {
        "configured": True,
        "level": level_name,
        "json": use_json,
        "file": file_path,
    }


def get_logger(name: str = "issue_fix_bot") -> logging.Logger:
    return logging.getLogger(name)
