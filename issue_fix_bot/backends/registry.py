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
    ),
    CliSpec(
        id="cursor-agent",
        label="Cursor Agent",
        executable="cursor-agent",
        version_args=("--version",),
        fix_args=("-p",),
        readonly_args=("-p",),
        notes="使用本机 Cursor Agent 登录态；提示词经 stdin 传入，只读模式依赖改动检查",
    ),
    CliSpec(
        id="deepseek-harness",
        label="DeepSeek Harness",
        executable="dsh",
        version_args=("--version",),
        fix_args=(
            "--profile",
            "headless",
            "--permission-mode",
            "workspace-write",
        ),
        readonly_args=(
            "--profile",
            "headless",
            "--permission-mode",
            "read-only",
        ),
        notes=(
            "使用 DSH headless；提示词经 stdin 传入，需要 DEEPSEEK_API_KEY "
            "或 DSH 已保存的凭证"
        ),
        runnable=True,
        capabilities=("repo_read", "patch", "test"),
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


def _cli_descriptor(spec: CliSpec, *, path: str | None, version: str | None) -> RuntimeDescriptor:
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
        descriptors.append(_cli_descriptor(spec, path=path, version=version))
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
        status = "ready" if item.runnable else ("detected" if item.detected else "missing")
        detail = item.version or item.notes or ""
        lines.append(f"{item.id:<19} {item.kind:<5} {status:<9} {detail}")
    return "\n".join(lines) + "\n"
