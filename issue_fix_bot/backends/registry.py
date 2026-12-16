"""Detect local coding-agent CLIs and resolve the configured backend."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass

from issue_fix_bot.backends.base import RuntimeDescriptor

API_BACKEND_ID = "api"
_CACHE_TTL_SECONDS = 60.0
_cache: tuple[float, tuple[RuntimeDescriptor, ...]] | None = None


@dataclass(frozen=True)
class CliSpec:
    id: str
    label: str
    executable: str
    version_args: tuple[str, ...]
    fix_args: tuple[str, ...]
    readonly_args: tuple[str, ...]
    notes: str
    runnable: bool = True
    capabilities: tuple[str, ...] = ("repo_read", "patch", "test")
    auth_args: tuple[str, ...] = ()
    auth_env_keys: tuple[str, ...] = ()
    auth_hint: str | None = None
    model_flag: str | None = None
    fix_env: tuple[tuple[str, str], ...] = ()
    readonly_env: tuple[tuple[str, str], ...] = ()


# Defaults are intentionally conservative and easy to override per repository
# with ``backend_args``. CLIs change flags between releases, so detection and
# explicit version pinning matter more than a clever universal command line.
CLI_SPECS: tuple[CliSpec, ...] = (
    CliSpec(
        id="claude-code",
        label="Claude Code",
        executable="claude",
        version_args=("--version",),
        fix_args=(
            "--print",
            "--output-format",
            "text",
            "--permission-mode",
            "acceptEdits",
        ),
        readonly_args=(
            "--print",
            "--output-format",
            "text",
            "--permission-mode",
            "plan",
        ),
        notes=(
            "使用本机 Claude Code 登录态；提示词经 stdin 传入，"
            "fix 允许改文件，explain/review 使用 plan 模式"
        ),
        auth_args=("auth", "status"),
        auth_env_keys=("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"),
        auth_hint="claude auth login 或 claude setup-token",
        model_flag="--model",
    ),
    CliSpec(
        id="codex",
        label="Codex",
        executable="codex",
        version_args=("--version",),
        fix_args=("exec", "--sandbox", "workspace-write"),
        readonly_args=("exec", "--sandbox", "read-only"),
        notes=(
            "使用本机 Codex 登录态；提示词经 stdin 传入，"
            "fix 使用 workspace-write，explain/review 使用 read-only"
        ),
        auth_args=("login", "status"),
        auth_env_keys=("CODEX_API_KEY", "OPENAI_API_KEY"),
        auth_hint="codex login、codex login --with-api-key 或设置 CODEX_API_KEY",
        model_flag="--model",
    ),
    CliSpec(
        id="cursor-agent",
        label="Cursor Agent",
        executable="cursor-agent",
        version_args=("--version",),
        fix_args=("-p",),
        readonly_args=("-p",),
        notes="使用本机 Cursor Agent 登录态；提示词经 stdin 传入，只读模式依赖改动检查",
        auth_args=("status",),
        auth_env_keys=("CURSOR_API_KEY",),
        auth_hint="cursor-agent login 或设置 CURSOR_API_KEY",
        model_flag="--model",
    ),
    CliSpec(
        id="deepseek-harness",
        label="DeepSeek Harness",
        executable="dsh",
        version_args=("--version",),
        fix_args=("--profile", "headless"),
        readonly_args=("--profile", "headless"),
        notes=(
            "使用 DSH headless；提示词经 stdin 传入，需要 DEEPSEEK_API_KEY "
            "或 DSH 已保存的凭证"
        ),
        runnable=True,
        capabilities=("repo_read", "patch", "test"),
        auth_env_keys=("DEEPSEEK_API_KEY",),
        auth_hint="设置 DEEPSEEK_API_KEY 或在 DSH 中保存凭证",
        fix_env=(("DSH_PERMISSION_MODE", "workspace-write"),),
        readonly_env=(("DSH_PERMISSION_MODE", "read-only"),),
    ),
)

SPEC_BY_ID = {spec.id: spec for spec in CLI_SPECS}
CLI_BACKEND_IDS = tuple(spec.id for spec in CLI_SPECS)
ALL_BACKEND_IDS = (API_BACKEND_ID, *CLI_BACKEND_IDS)


def _version_of(executable: str, args: tuple[str, ...]) -> str | None:
    try:
        completed = subprocess.run(
            [executable, *args],
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=4,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    output = (completed.stdout or "").strip()
    if not output:
        return None
    line = output.splitlines()[0].strip()
    return line[:120] or None


def _auth_status(
    spec: CliSpec,
    *,
    path: str | None,
    env: Mapping[str, str] | None,
) -> tuple[bool | None, str | None]:
    source = env if env is not None else os.environ
    for key in spec.auth_env_keys:
        if (source.get(key) or "").strip():
            return True, f"环境变量 {key}"
    if not path or not spec.auth_args:
        return None, spec.auth_hint
    try:
        completed = subprocess.run(
            [path, *spec.auth_args],
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=6,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, spec.auth_hint
    output = (completed.stdout or "").strip()
    if not output:
        return None, spec.auth_hint
    if spec.id == "claude-code":
        try:
            import json

            data = json.loads(output)
        except (ValueError, TypeError):
            data = None
        if isinstance(data, dict) and isinstance(data.get("loggedIn"), bool):
            return bool(data["loggedIn"]), spec.auth_hint
    lowered = output.lower()
    if "not logged in" in lowered or "not authenticated" in lowered:
        return False, spec.auth_hint
    if "api key configured" in lowered or "api key is configured" in lowered:
        return True, spec.auth_hint
    if "logged in" in lowered or "authenticated" in lowered:
        return True, spec.auth_hint
    return None, spec.auth_hint


def _api_descriptor() -> RuntimeDescriptor:
    return RuntimeDescriptor(
        id=API_BACKEND_ID,
        label="API 模型",
        kind="api",
        command=None,
        detected=True,
        runnable=True,
        notes="mini-swe-agent + LiteLLM；需要 Provider API Key",
        capabilities=("repo_read", "patch", "test", "cost_tracking", "model_failover"),
    )


def _cli_descriptor(
    spec: CliSpec,
    *,
    path: str | None,
    version: str | None,
    authenticated: bool | None,
) -> RuntimeDescriptor:
    detected = bool(path)
    if not detected:
        notes = f"未找到可执行文件 {spec.executable}"
    elif not spec.runnable:
        notes = spec.notes
    else:
        notes = spec.notes
    return RuntimeDescriptor(
        id=spec.id,
        label=spec.label,
        kind="cli",
        command=path or spec.executable,
        detected=detected,
        runnable=detected and spec.runnable,
        version=version,
        notes=notes,
        capabilities=spec.capabilities,
        authenticated=authenticated,
        auth_hint=spec.auth_hint,
    )


def detect_runtimes(
    *,
    env: Mapping[str, str] | None = None,
    use_cache: bool = True,
) -> list[RuntimeDescriptor]:
    """Return the API backend plus every local CLI we can detect."""
    global _cache
    now = time.monotonic()
    if use_cache and _cache is not None and now - _cache[0] < _CACHE_TTL_SECONDS:
        return list(_cache[1])

    search_path = env.get("PATH") if env is not None else None
    descriptors = [_api_descriptor()]
    for spec in CLI_SPECS:
        path = shutil.which(spec.executable, path=search_path)
        version = _version_of(path, spec.version_args) if path else None
        authenticated, _hint = _auth_status(spec, path=path, env=env)
        descriptors.append(
            _cli_descriptor(
                spec,
                path=path,
                version=version,
                authenticated=authenticated,
            )
        )
    _cache = (now, tuple(descriptors))
    return list(descriptors)


def clear_runtime_cache() -> None:
    global _cache
    _cache = None


def get_runtime(
    backend_id: str,
    *,
    env: Mapping[str, str] | None = None,
) -> RuntimeDescriptor:
    normalized = (backend_id or API_BACKEND_ID).strip().lower()
    for descriptor in detect_runtimes(env=env, use_cache=True):
        if descriptor.id == normalized:
            return descriptor
    raise ValueError(
        f"unknown agent backend: {backend_id!r}; expected one of {', '.join(ALL_BACKEND_IDS)}"
    )


def resolve_backend_id(
    config: object,
    *,
    env: Mapping[str, str] | None = None,
) -> str:
    """Resolve backend from BotConfig, then env, then the API default."""
    configured = str(getattr(config, "agent_backend", "") or "").strip().lower()
    if configured:
        return configured
    source = env if env is not None else os.environ
    from_env = (source.get("ISSUE_FIX_BOT_AGENT_BACKEND") or "").strip().lower()
    return from_env or API_BACKEND_ID


def render_runtime_table(runtimes: list[RuntimeDescriptor]) -> str:
    lines = ["ID                  KIND  STATUS    VERSION / NOTES"]
    for item in runtimes:
        if not item.detected:
            status = "missing"
        elif not item.runnable:
            status = "detected"
        elif item.authenticated is False:
            status = "no-login"
        else:
            status = "ready"
        detail = item.version or item.notes or ""
        lines.append(f"{item.id:<19} {item.kind:<5} {status:<9} {detail}")
    return "\n".join(lines) + "\n"
