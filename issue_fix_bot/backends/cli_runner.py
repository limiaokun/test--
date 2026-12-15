"""Run a local coding CLI through the configured backend contract."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

from issue_fix_bot.backends.base import CliRunResult
from issue_fix_bot.backends.registry import (
    API_BACKEND_ID,
    SPEC_BY_ID,
    get_runtime,
)
from issue_fix_bot.models import RunContext
from issue_fix_bot.process import sanitize_text, sanitized_env

_MAX_OUTPUT_CHARS = 120_000


def _mode_key(mode: str) -> str:
    return "readonly" if mode in {"explain", "review"} else "fix"


def _split_command(command: str) -> list[str]:
    value = command.strip()
    if not value:
        return []
    candidate = Path(value)
    if candidate.is_file():
        return [str(candidate)]
    return shlex.split(value, posix=os.name != "nt")


def build_cli_command(
    *,
    backend_id: str,
    context: RunContext,
    prompt: str,
) -> tuple[list[str], list[str]]:
    """Build argv and a prompt-redacted display form."""
    if backend_id == API_BACKEND_ID:
        raise ValueError("api backend is handled by the mini-swe runner")
    spec = SPEC_BY_ID.get(backend_id)
    if spec is None:
        raise ValueError(f"unknown agent backend: {backend_id}")
    descriptor = get_runtime(backend_id)
    if not descriptor.detected:
        raise RuntimeError(
            f"agent backend {backend_id!r} is not installed on this host"
        )
    if not descriptor.runnable:
        raise RuntimeError(
            f"agent backend {backend_id!r} is detected but not runnable yet: "
            f"{descriptor.notes or 'adapter not implemented'}"
        )

    config = context.config
    command_override = str(getattr(config, "backend_command", "") or "").strip()
    executable = (
        _split_command(command_override)
        if command_override
        else [descriptor.command or spec.executable]
    )
    custom_args = [
        str(item) for item in (getattr(config, "backend_args", None) or [])
    ]
    defaults = spec.fix_args if _mode_key(context.mode) == "fix" else spec.readonly_args
    args = custom_args or list(defaults)
    permission_mode = str(
        getattr(config, "backend_permission_mode", "") or ""
    ).strip()
    if not permission_mode:
        permission_mode = "acceptEdits" if _mode_key(context.mode) == "fix" else "plan"

    rendered: list[str] = []
    has_prompt_placeholder = False
    for arg in args:
        if "{prompt}" in arg:
            has_prompt_placeholder = True
            rendered.append(arg.replace("{prompt}", prompt))
        elif "{permission_mode}" in arg:
            rendered.append(arg.replace("{permission_mode}", permission_mode))
        else:
            rendered.append(arg)
    if not has_prompt_placeholder:
        rendered.append(prompt)

    argv = [*executable, *rendered]
    display = [
        *executable,
        *[
            "<prompt>" if prompt and prompt in item else item
            for item in rendered
        ],
    ]
    return argv, display


def run_cli_backend(
    *,
    backend_id: str,
    context: RunContext,
    repo_dir: Path,
    prompt: str,
) -> CliRunResult:
    argv, display = build_cli_command(
        backend_id=backend_id, context=context, prompt=prompt
    )
    executable = argv[0] if argv else backend_id
    if not (Path(executable).is_file() or shutil.which(executable)):
        raise RuntimeError(f"agent backend executable not found: {executable}")
    try:
        completed = subprocess.run(
            argv,
            cwd=repo_dir,
            env=sanitized_env(),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=context.config.timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        return CliRunResult(
            backend_id=backend_id,
            exit_code=-1,
            output=sanitize_text(str(output))[-_MAX_OUTPUT_CHARS:],
            timed_out=True,
            command_display=display,
        )
    output = sanitize_text(completed.stdout or "")[-_MAX_OUTPUT_CHARS:]
    return CliRunResult(
        backend_id=backend_id,
        exit_code=int(completed.returncode),
        output=output,
        timed_out=False,
        command_display=display,
    )
