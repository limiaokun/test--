from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any, Literal, Protocol

from minisweagent.environments.docker import DockerEnvironment
from minisweagent.environments.local import LocalEnvironment

from issue_fix_bot.config import BotConfig
from issue_fix_bot.process import is_secret_env_key, sanitize_text, sanitized_env, shell_invocation

SandboxMode = Literal["auto", "local", "docker"]
ResolvedSandbox = Literal["local", "docker"]

WORKSPACE_IN_CONTAINER = "/workspace"

# Block obvious privilege / escape / exfil patterns. This is a guardrail, not a full sandbox.
_BLOCKED_COMMAND_RE = re.compile(
    r"(?is)("
    r"\bsudo\b"
    r"|\b(docker|podman|nerdctl)\b"
    r"|/var/run/docker\.sock"
    r"|\bchmod\s+(?:-R\s+)?777\b"
    r"|\b(curl|wget)\b[^|;]*\|\s*(?:ba)?sh\b"
    r"|\bnc\b[^|;]*\s-e\b"
    r"|/(?:etc/shadow|root/\.ssh)\b"
    r")"
)


class SandboxEnvironment(Protocol):
    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict: ...

    def get_template_vars(self, **kwargs) -> dict: ...

    def cleanup(self) -> None: ...


class CommandBlockedError(RuntimeError):
    pass


def command_blocked_reason(command: str) -> str | None:
    text = (command or "").strip()
    if not text:
        return None
    match = _BLOCKED_COMMAND_RE.search(text)
    if match:
        return f"command blocked by sandbox policy: matched `{match.group(0).strip()}`"
    return None


def assert_command_allowed(command: str) -> None:
    reason = command_blocked_reason(command)
    if reason:
        raise CommandBlockedError(reason)


def docker_available(executable: str = "docker") -> bool:
    path = shutil.which(executable)
    if not path:
        return False
    try:
        completed = subprocess.run(
            [path, "info"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


def docker_image_available(image: str, executable: str = "docker") -> bool:
    path = shutil.which(executable)
    if not path:
        return False
    try:
        completed = subprocess.run(
            [path, "image", "inspect", image],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


def resolve_sandbox_mode(config: BotConfig) -> ResolvedSandbox:
    mode: SandboxMode = config.sandbox
    if mode == "local":
        return "local"
    if mode == "docker":
        if not docker_available():
            raise RuntimeError("sandbox=docker but the docker executable is unavailable")
        return "docker"
    if os.name == "nt":
        return "local"
    if docker_available() and docker_image_available(config.sandbox_image):
        return "docker"
    return "local"


def _blocked_execute_result(reason: str) -> dict[str, Any]:
    return {
        "output": sanitize_text(reason),
        "returncode": 126,
        "exception_info": sanitize_text(reason),
    }


class SafeLocalEnvironment(LocalEnvironment):
    def get_template_vars(self, **kwargs) -> dict:
        values = super().get_template_vars(**kwargs)
        return {key: value for key, value in values.items() if not is_secret_env_key(key)}

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict:
        command = str(action.get("command", ""))
        reason = command_blocked_reason(command)
        if reason:
            return _blocked_execute_result(reason)

        run_cwd = cwd or self.config.cwd or os.getcwd()
        args, shell = shell_invocation(command)
        process = subprocess.Popen(
            args,
            shell=shell,
            text=True,
            cwd=run_cwd,
            env=sanitized_env(self.config.env),
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",
        )
        try:
            stdout, _ = process.communicate(timeout=timeout or self.config.timeout)
            output = {
                "output": sanitize_text(stdout or ""),
                "returncode": process.returncode,
                "exception_info": "",
            }
        except Exception as exc:
            try:
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass
            stdout, _ = process.communicate()
            output = {
                "output": sanitize_text(stdout or ""),
                "returncode": -1,
                "exception_info": sanitize_text(f"Command failed: {exc}"),
            }
        self._check_finished(output)
        return output

    def cleanup(self) -> None:
        return None


class SafeDockerEnvironment(DockerEnvironment):
    def get_template_vars(self, **kwargs) -> dict:
        values = super().get_template_vars(**kwargs)
        return {key: value for key, value in values.items() if not is_secret_env_key(key)}

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict:
        command = str(action.get("command", ""))
        reason = command_blocked_reason(command)
        if reason:
            return _blocked_execute_result(reason)
        result = super().execute(action, cwd=cwd, timeout=timeout)
        result["output"] = sanitize_text(str(result.get("output", "")))
        if result.get("exception_info"):
            result["exception_info"] = sanitize_text(str(result["exception_info"]))
        return result


def _docker_run_args(repo_dir: Path, *, network: str) -> list[str]:
    repo = str(repo_dir.resolve())
    args = [
        "--rm",
        "--workdir",
        WORKSPACE_IN_CONTAINER,
        "-v",
        f"{repo}:{WORKSPACE_IN_CONTAINER}",
        f"--network={network}",
        "--security-opt",
        "no-new-privileges",
    ]
    uv_path = shutil.which("uv")
    if uv_path:
        args.extend(["-v", f"{uv_path}:/usr/local/bin/uv:ro"])
    return args


def _docker_env() -> dict[str, str]:
    path_parts = [
        f"{WORKSPACE_IN_CONTAINER}/.venv/bin",
        "/usr/local/bin",
        "/usr/bin",
        "/bin",
    ]
    env = {
        "HOME": f"{WORKSPACE_IN_CONTAINER}/.issue-fix-bot/home",
        "PATH": ":".join(path_parts),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy"):
        value = os.environ.get(key)
        if value and not is_secret_env_key(key):
            env[key] = value
    return env


def create_environment(
    config: BotConfig, repo_dir: Path
) -> tuple[SandboxEnvironment, ResolvedSandbox]:
    mode = resolve_sandbox_mode(config)
    timeout = min(120, config.timeout_seconds)
    if mode == "local":
        return SafeLocalEnvironment(cwd=str(repo_dir), timeout=timeout), mode

    (repo_dir / ".issue-fix-bot" / "home").mkdir(parents=True, exist_ok=True)
    environment = SafeDockerEnvironment(
        image=config.sandbox_image,
        cwd=WORKSPACE_IN_CONTAINER,
        timeout=timeout,
        env=_docker_env(),
        forward_env=[],
        run_args=_docker_run_args(repo_dir, network=config.sandbox_network),
        container_timeout=f"{max(config.timeout_seconds // 60, 1)}m",
    )
    return environment, mode
