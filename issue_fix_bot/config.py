from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ModeModels(BaseModel):
    """Optional per-mode primary model overrides."""

    model_config = ConfigDict(extra="forbid")

    fix: str | None = None
    explain: str | None = None
    review: str | None = None
    ci_fix: str | None = None


class BotConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str | None = None
    fallback_models: list[str] = Field(default_factory=list)
    mode_models: ModeModels = Field(default_factory=ModeModels)
    # Execution backend: empty/"" -> API model (mini-swe + LiteLLM).
    # CLI ids: claude-code, codex, cursor-agent, deepseek-harness.
    agent_backend: str = ""
    backend_command: str | None = None
    backend_args: list[str] = Field(default_factory=list)
    backend_permission_mode: str | None = None
    # Optional model name passed to the CLI (Codex/Claude Code/Cursor Agent).
    backend_model: str | None = None
    # Local gateways (e.g. Magpie) break when corporate proxy env is inherited.
    backend_clear_proxy: bool = False
    # Explicit opt-in for CLI credentials the backend needs (e.g. DEEPSEEK_API_KEY).
    backend_env_allowlist: list[str] = Field(default_factory=list)
    test_command: str | None = None
    allowed_paths: list[str] = Field(default_factory=lambda: ["**"])
    forbidden_paths: list[str] = Field(
        default_factory=lambda: [
            ".git/**",
            ".github/workflows/**",
            ".github/issue-fix-bot.yml",
            ".env",
            ".env.*",
            "**/__pycache__/**",
            "**/*.py[cod]",
            ".pytest_cache/**",
            ".ruff_cache/**",
            ".mypy_cache/**",
        ]
    )
    max_steps: int = Field(default=30, ge=1, le=200)
    timeout_seconds: int = Field(default=1800, ge=60, le=7200)
    cost_limit: float = Field(default=3.0, gt=0, le=100)
    daily_cost_limit: float | None = Field(default=10.0, ge=0.1, le=1000)
    sandbox: Literal["auto", "local", "docker"] = "auto"
    sandbox_image: str = "issue-fix-bot-sandbox:ci"
    # Default deny outbound network inside the agent container.
    sandbox_network: Literal["bridge", "none"] = "none"
    sandbox_memory_mb: int = Field(default=2048, ge=256, le=32768)
    sandbox_cpus: float = Field(default=2.0, gt=0.1, le=32.0)
    sandbox_pids_limit: int = Field(default=256, ge=32, le=10000)
    sandbox_read_only_root: bool = True
    sandbox_forward_proxy: bool = False
    # Docker --user: "host" = current uid:gid on POSIX; "none" = image default;
    # otherwise pass through (e.g. "1000:1000" or "65534:65534").
    sandbox_user: str = "host"
    max_patch_bytes: int = Field(default=2_000_000, ge=1024, le=20_000_000)
    max_comment_chars: int = Field(default=20_000, ge=1000, le=60_000)
    ci_fix_enabled: bool = True
    ci_fix_workflow_name: str = "CI"
    ci_fix_branches: list[str] = Field(default_factory=lambda: ["main"])
    max_ci_log_chars: int = Field(default=30_000, ge=2000, le=100_000)

    @field_validator("ci_fix_branches")
    @classmethod
    def ci_fix_branches_must_not_be_empty(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item and item.strip()]
        if not cleaned:
            raise ValueError("ci_fix_branches must contain at least one branch")
        return cleaned

    @field_validator("ci_fix_workflow_name")
    @classmethod
    def ci_fix_workflow_name_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("ci_fix_workflow_name must not be blank")
        return cleaned

    @field_validator("sandbox_image")
    @classmethod
    def sandbox_image_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("sandbox_image must not be blank")
        return cleaned

    @field_validator("fallback_models")
    @classmethod
    def fallback_models_must_not_contain_empty_values(cls, value: list[str]) -> list[str]:
        if any(not str(item).strip() for item in value):
            raise ValueError("fallback_models cannot contain empty values")
        return [item.strip() for item in value]

    @field_validator("agent_backend")
    @classmethod
    def agent_backend_must_be_known(cls, value: str) -> str:
        cleaned = (value or "").strip().lower()
        if not cleaned:
            return ""
        allowed = {"api", "claude-code", "codex", "cursor-agent", "deepseek-harness"}
        if cleaned not in allowed:
            raise ValueError(
                "agent_backend must be one of: " + ", ".join(sorted(allowed))
            )
        return cleaned

    @field_validator("backend_args")
    @classmethod
    def backend_args_must_not_contain_empty_values(cls, value: list[str]) -> list[str]:
        if any(not str(item).strip() for item in value):
            raise ValueError("backend_args cannot contain empty values")
        return [str(item).strip() for item in value]

    @field_validator("backend_env_allowlist")
    @classmethod
    def backend_env_allowlist_must_not_contain_empty_values(
        cls, value: list[str]
    ) -> list[str]:
        if any(not str(item).strip() for item in value):
            raise ValueError("backend_env_allowlist cannot contain empty values")
        return [str(item).strip() for item in value]

    @field_validator("allowed_paths")
    @classmethod
    def allowed_paths_must_not_be_empty(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("allowed_paths must contain at least one pattern")
        return value

    @field_validator("forbidden_paths")
    @classmethod
    def forbidden_paths_must_not_contain_empty_values(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("forbidden_paths cannot contain empty patterns")
        return value


def load_bot_config_data(path: Path) -> dict:
    """Load raw YAML mapping for layered merges; missing file yields {}."""
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"config must be a YAML mapping: {path}")
    # Validate against BotConfig while preserving only declared keys for merges.
    BotConfig.model_validate(data)
    return data


def load_bot_config(path: Path) -> BotConfig:
    data = load_bot_config_data(path)
    return BotConfig.model_validate(data) if data else BotConfig()
