from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from issue_fix_bot.config import BotConfig, load_bot_config_data

FLEET_CONFIG_NAME = "issue-fix-bot.fleet.yml"
LOCAL_CONFIG_RELATIVE = Path(".github") / "issue-fix-bot.yml"


class RepoOverride(BaseModel):
    """Per-repository policy overlay on top of defaults + local config."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("settings")
    @classmethod
    def settings_must_be_bot_config_partial(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise ValueError("settings must be a mapping")
        # Validate keys/types against BotConfig without requiring a full document.
        BotConfig.model_validate({**BotConfig().model_dump(), **value})
        return value


class FleetConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    require_allowlist: bool = False
    fleet_daily_cost_limit: float | None = Field(default=None, ge=0.1, le=10_000)
    queue_enabled: bool = False
    queue_backend: Literal["file", "redis"] = "file"
    queue_directory: str = ".issue-fix-bot/queue"
    queue_redis_url: str | None = None
    queue_redis_prefix: str = "issue-fix-bot"
    queue_max_inflight: int = Field(default=2, ge=1, le=32)
    queue_max_attempts: int = Field(default=3, ge=1, le=20)
    queue_retry_backoff_seconds: float = Field(default=5.0, ge=0.1, le=3600)
    queue_lease_seconds: float = Field(default=120.0, ge=10.0, le=3600)
    defaults: dict[str, Any] = Field(default_factory=dict)
    repositories: dict[str, RepoOverride] = Field(default_factory=dict)

    @field_validator("queue_directory", "queue_redis_prefix")
    @classmethod
    def queue_strings_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("value must not be blank")
        return cleaned

    @field_validator("queue_redis_url")
    @classmethod
    def queue_redis_url_must_look_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not cleaned.startswith(("redis://", "rediss://", "unix://")):
            raise ValueError("queue_redis_url must start with redis://, rediss://, or unix://")
        return cleaned

    @field_validator("defaults")
    @classmethod
    def defaults_must_be_bot_config_partial(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise ValueError("defaults must be a mapping")
        BotConfig.model_validate({**BotConfig().model_dump(), **value})
        return value

    @field_validator("repositories")
    @classmethod
    def repository_keys_must_be_full_names(
        cls, value: dict[str, RepoOverride]
    ) -> dict[str, RepoOverride]:
        normalized: dict[str, RepoOverride] = {}
        for key, override in value.items():
            name = key.strip()
            if "/" not in name or name.count("/") != 1:
                raise ValueError(f"repository key must be owner/name, got {key!r}")
            owner, repo = name.split("/", 1)
            if not owner or not repo:
                raise ValueError(f"repository key must be owner/name, got {key!r}")
            normalized[f"{owner}/{repo}"] = override
        return normalized


@dataclass(frozen=True)
class EffectiveBotConfig:
    config: BotConfig
    enabled: bool
    fleet_path: Path | None
    repository: str | None
    disabled_reason: str | None = None


def default_fleet_path(repo_root: Path) -> Path:
    return repo_root / ".github" / FLEET_CONFIG_NAME


def load_fleet_config(path: Path) -> FleetConfig:
    if not path.exists():
        return FleetConfig()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"fleet config must be a YAML mapping: {path}")
    return FleetConfig.model_validate(data)


def _merge_bot_config(*layers: dict[str, Any]) -> BotConfig:
    merged: dict[str, Any] = BotConfig().model_dump()
    for layer in layers:
        if not layer:
            continue
        merged.update(layer)
    return BotConfig.model_validate(merged)


def resolve_effective_bot_config(
    *,
    local_data: dict[str, Any],
    fleet: FleetConfig,
    repository: str | None,
    fleet_path: Path | None = None,
) -> EffectiveBotConfig:
    override = fleet.repositories.get(repository) if repository else None
    baseline = _merge_bot_config(local_data)

    if fleet.require_allowlist:
        if not repository:
            return EffectiveBotConfig(
                config=baseline,
                enabled=False,
                fleet_path=fleet_path,
                repository=repository,
                disabled_reason="fleet require_allowlist is set but repository is unknown",
            )
        if override is None:
            return EffectiveBotConfig(
                config=baseline,
                enabled=False,
                fleet_path=fleet_path,
                repository=repository,
                disabled_reason=f"{repository} is not in the fleet allowlist",
            )

    if override is not None and not override.enabled:
        return EffectiveBotConfig(
            config=baseline,
            enabled=False,
            fleet_path=fleet_path,
            repository=repository,
            disabled_reason=f"{repository} is disabled in fleet config",
        )

    settings = override.settings if override is not None else {}
    # Layering: schema defaults < fleet defaults < local YAML keys < repo settings.
    config = _merge_bot_config(fleet.defaults, local_data, settings)
    return EffectiveBotConfig(
        config=config,
        enabled=True,
        fleet_path=fleet_path,
        repository=repository,
    )


def load_effective_bot_config(
    repo_root: Path,
    *,
    repository: str | None = None,
    fleet_path: Path | None = None,
) -> EffectiveBotConfig:
    local_path = repo_root / LOCAL_CONFIG_RELATIVE
    local_data = load_bot_config_data(local_path)
    path = fleet_path if fleet_path is not None else default_fleet_path(repo_root)
    if not path.exists():
        return EffectiveBotConfig(
            config=_merge_bot_config(local_data),
            enabled=True,
            fleet_path=None,
            repository=repository,
        )
    fleet = load_fleet_config(path)
    return resolve_effective_bot_config(
        local_data=local_data,
        fleet=fleet,
        repository=repository,
        fleet_path=path,
    )
