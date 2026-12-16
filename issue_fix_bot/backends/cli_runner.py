"""Run a local coding CLI through the configured backend contract."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

from issue_fix_bot.backends.base import CliInvocation, CliRunResult
from issue_fix_bot.backends.codex_models import pick_codex_model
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
    candidate = Path(value.strip('"').strip("'"))
    if candidate.is_file():
        return [str(candidate)]
    tokens = shlex.split(value, posix=os.name != "nt")
    # Windows shlex keeps surrounding quotes; paths with spaces are still usable.
    return [
        token[1:-1]
        if len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}
        else token
        for token in tokens
    ]


def _resolve_executable(parts: list[str]) -> tuple[list[str], str | None]:
    if not parts:
        return [], None
    first = parts[0]
    executable = first if Path(first).is_file() else shutil.which(first)
    if not executable:
        return parts, None
    return [executable, *parts[1:]], executable


def _is_windows_batch(executable: str) -> bool:
    return os.name == "nt" and Path(executable).suffix.lower() in {".cmd", ".bat"}


def build_cli_command(
    *,
    backend_id: str,
    context: RunContext,
    prompt: str,
) -> CliInvocation:
    """Build an invocation that never puts untrusted prompts into batch argv."""
    if backend_id == API_BACKEND_ID:
        raise ValueError("api backend is handled by the mini-swe runner")
    spec = SPEC_BY_ID.get(backend_id)
    if spec is None:
        raise ValueError(f"unknown agent backend: {backend_id}")

    config = context.config
    command_override = str(getattr(config, "backend_command", "") or "").strip()
    if command_override:
        if not spec.runnable:
            raise RuntimeError(
                f"agent backend {backend_id!r} is not runnable yet: "
                f"{spec.notes or 'adapter not implemented'}"
            )
        executable, resolved = _resolve_executable(_split_command(command_override))
        if not resolved:
            raise RuntimeError(
                f"agent backend {backend_id!r} command not found: {command_override}"
            )
    else:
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
        if descriptor.authenticated is False:
            raise RuntimeError(
                f"agent backend {backend_id!r} is installed but not logged in: "
                f"{descriptor.auth_hint or 'complete the CLI login first'}"
            )
        executable = [descriptor.command or spec.executable]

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
    display_args: list[str] = []
    model = (
        str(getattr(config, "backend_model", "") or "").strip()
        or (os.environ.get("ISSUE_FIX_BOT_BACKEND_MODEL") or "").strip()
    )
    if model.lower() == "auto":
        if backend_id != "codex":
            raise RuntimeError("backend_model=auto is only supported for Codex")
        model = pick_codex_model(
            executable[0],
            env=_backend_env(
                config,
                spec=spec,
                mode_key=_mode_key(context.mode),
            ),
        ) or ""
        if not model:
            raise RuntimeError("Codex model catalog returned no usable model")
    if model and spec.model_flag:
        rendered.extend([spec.model_flag, model])
        display_args.extend([spec.model_flag, model])
    has_prompt_placeholder = False
    for arg in args:
        actual = arg.replace("{permission_mode}", permission_mode)
        shown = arg.replace("{permission_mode}", permission_mode)
        if "{prompt}" in actual:
            has_prompt_placeholder = True
            actual = actual.replace("{prompt}", prompt)
            shown = shown.replace("{prompt}", "<prompt>")
        rendered.append(actual)
        display_args.append(shown)

    if has_prompt_placeholder and _is_windows_batch(executable[0]):
        raise RuntimeError(
            f"agent backend {backend_id!r} uses a Windows batch launcher; "
            "remove {prompt} from backend_args so the prompt is sent via stdin, "
            "or configure a native .exe as backend_command"
        )

    argv = [*executable, *rendered]
    display = [*executable, *display_args]
    stdin_text = None if has_prompt_placeholder else prompt
    if stdin_text is not None:
        display.append("<stdin>")
    return CliInvocation(argv=argv, display=display, stdin_text=stdin_text)


def _backend_env(
    config: object,
    *,
    spec: object | None = None,
    mode_key: str = "fix",
) -> dict[str, str]:
    env = sanitized_env()
    clear_proxy = bool(getattr(config, "backend_clear_proxy", False))
    if (os.environ.get("ISSUE_FIX_BOT_BACKEND_CLEAR_PROXY") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        clear_proxy = True
    if clear_proxy:
        for key in list(env):
            if key.lower() in {"http_proxy", "https_proxy", "all_proxy"}:
                env.pop(key, None)
        existing = env.get("NO_PROXY") or env.get("no_proxy") or ""
        local = ["localhost", "127.0.0.1", "::1"]
        env["NO_PROXY"] = ",".join(
            [item for item in [existing, *local] if item]
        )
        env["no_proxy"] = env["NO_PROXY"]
    for key in getattr(config, "backend_env_allowlist", None) or []:
        value = os.environ.get(str(key))
        if value:
            env[str(key)] = value
    pairs = ()
    if spec is not None:
        pairs = getattr(spec, "fix_env" if mode_key == "fix" else "readonly_env", ())
    for key, value in pairs:
        env[str(key)] = str(value)
    return env


def run_cli_backend(
    *,
    backend_id: str,
    context: RunContext,
    repo_dir: Path,
    prompt: str,
) -> CliRunResult:
    invocation = build_cli_command(
        backend_id=backend_id, context=context, prompt=prompt
    )
    argv = invocation.argv
    executable = argv[0] if argv else backend_id
    if not (Path(executable).is_file() or shutil.which(executable)):
        raise RuntimeError(f"agent backend executable not found: {executable}")
    try:
        completed = subprocess.run(
            argv,
            cwd=repo_dir,
            env=_backend_env(
                context.config,
                spec=SPEC_BY_ID.get(backend_id),
                mode_key=_mode_key(context.mode),
            ),
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            input=invocation.stdin_text,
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
            command_display=invocation.display,
        )
    output = sanitize_text(completed.stdout or "")[-_MAX_OUTPUT_CHARS:]
    return CliRunResult(
        backend_id=backend_id,
        exit_code=int(completed.returncode),
        output=output,
        timed_out=False,
        command_display=invocation.display,
    )
