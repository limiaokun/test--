from __future__ import annotations

import os
import re
from collections.abc import Iterable

from issue_fix_bot.config import BotConfig

DEFAULT_MODEL = "deepseek/deepseek-flash"

# Provider/API failures that are worth trying on another model.
_RETRYABLE_NAME_RE = re.compile(
    r"(RateLimit|APIConnection|Timeout|ServiceUnavailable|InternalServer|"
    r"APIError|BadGateway|GatewayTimeout|Overloaded)",
    re.IGNORECASE,
)
_RETRYABLE_MESSAGE_RE = re.compile(
    r"(rate[_ ]?limit|too many requests|temporar(?:y|ily)|timeout|timed out|"
    r"connection (?:reset|refused|aborted)|unavailable|overloaded|503|502|429)",
    re.IGNORECASE,
)


def _dedupe(models: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in models:
        name = (item or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        result.append(name)
    return result


def resolve_primary_model(
    config: BotConfig,
    mode: str,
    *,
    override: str | None = None,
) -> str:
    if override and override.strip():
        return override.strip()
    mode_model = getattr(config.mode_models, mode, None)
    if isinstance(mode_model, str) and mode_model.strip():
        return mode_model.strip()
    if config.model and config.model.strip():
        return config.model.strip()
    env_model = os.getenv("ISSUE_FIX_BOT_MODEL")
    if env_model and env_model.strip():
        return env_model.strip()
    return DEFAULT_MODEL


def resolve_model_candidates(
    config: BotConfig,
    mode: str,
    *,
    override: str | None = None,
) -> list[str]:
    primary = resolve_primary_model(config, mode, override=override)
    # CLI/env override still keeps configured fallbacks unless override is forced alone.
    # When override is set, treat it as the head of the chain and keep fallbacks.
    return _dedupe([primary, *config.fallback_models])


def is_retryable_model_error(exc: BaseException) -> bool:
    name = type(exc).__name__
    if _RETRYABLE_NAME_RE.search(name):
        return True
    message = str(exc)
    if _RETRYABLE_MESSAGE_RE.search(message):
        return True
    # litellm sometimes wraps the real error
    cause = exc.__cause__ or getattr(exc, "__context__", None)
    if isinstance(cause, BaseException) and cause is not exc:
        return is_retryable_model_error(cause)
    return False
