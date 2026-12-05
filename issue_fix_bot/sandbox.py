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
    r"|\b(docker|podman|nerdctl|kubectl|crictl)\b"
    r"|/var/run/docker\.sock"
    r"|\bchmod\s+(?:-R\s+)?777\b"
    r"|\b(curl|wget)\b[^|;]*\|\s*(?:ba)?sh\b"
    r"|\b(curl|wget|python|python3|node)\b[^\n|;]*"
    r"(?:169\.254\.169\.254|metadata\.google\.internal|metadata\.azure\.com)"
    r"|\bnc\b[^|;]*\s-e\b"
    r"|\bncat\b[^|;]*\s(?:-e|--exec)\b"
    r"|/(?:etc/(?:shadow|passwd|sudoers)|root/\.ssh)\b"
    r"|\brm\s+(?:-[a-zA-Z]*\s+)*/(?:\s|$|\*)"
    r"|\b(mkfs|iptables|nft|mount|umount|losetup|useradd|usermod|passwd)\b"
    r"|\bdd\b[^\n|;]*\bof=/dev/"
    r"|/(?:proc/sys/kernel|sys/firmware)\b"
    r"|\bpowershell\b[^\n|;]*(?:DownloadString|IEX|Invoke-Expression|FromBase64String)"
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
    """Local sandbox with EXE-023 permission injection + EXE-025 kill-on-timeout."""

    def __init__(self, *args: Any, bot_config: BotConfig | None = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._bot_config = bot_config

    def get_template_vars(self, **kwargs) -> dict:
        values = super().get_template_vars(**kwargs)
        return {key: value for key, value in values.items() if not is_secret_env_key(key)}

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict:
        from issue_fix_bot.sandbox_policy import command_permission_blocked_reason

        command = str(action.get("command", ""))
        reason = command_permission_blocked_reason(command, config=self._bot_config)
        if reason:
            return _blocked_execute_result(reason)

        run_cwd = cwd or self.config.cwd or os.getcwd()
        args, shell = shell_invocation(command)
        env = sanitized_env(self.config.env)
        process = subprocess.Popen(
            args,
            shell=shell,
            text=True,
            cwd=run_cwd,
            env=env,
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
            self._kill_process_tree(process)
            stdout, _ = process.communicate()
            output = {
                "output": sanitize_text(stdout or ""),
                "returncode": -1,
                "exception_info": sanitize_text(f"Command failed: {exc}"),
            }
        self._check_finished(output)
        return output

    def _kill_process_tree(self, process: subprocess.Popen[str]) -> None:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass

    def cleanup(self) -> None:
        return None


class SafeDockerEnvironment(DockerEnvironment):
    def __init__(self, *args: Any, bot_config: BotConfig | None = None, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self._bot_config = bot_config

    def get_template_vars(self, **kwargs) -> dict:
        values = super().get_template_vars(**kwargs)
        return {key: value for key, value in values.items() if not is_secret_env_key(key)}

    def execute(self, action: dict, cwd: str = "", *, timeout: int | None = None) -> dict:
        from issue_fix_bot.sandbox_policy import command_permission_blocked_reason

        command = str(action.get("command", ""))
        reason = command_permission_blocked_reason(command, config=self._bot_config)
        if reason:
            return _blocked_execute_result(reason)
        result = super().execute(action, cwd=cwd, timeout=timeout)
        result["output"] = sanitize_text(str(result.get("output", "")))
        if result.get("exception_info"):
            result["exception_info"] = sanitize_text(str(result["exception_info"]))
        return result

    def cleanup(self) -> None:
        # Prefer parent cleanup (stops container); swallow errors so agent finally always runs.
        try:
            super().cleanup()
        except Exception:  # noqa: BLE001
            return None


def resolve_sandbox_user(config: BotConfig) -> str | None:
    """Return docker --user value, or None to keep the image default."""
    raw = (config.sandbox_user or "").strip()
    if not raw or raw.lower() in {"none", "default", "image"}:
        return None
    if raw.lower() == "host":
        if os.name == "nt":
            # Docker Desktop on Windows does not map host UIDs the same way.
            return "65534:65534"
        try:
            return f"{os.getuid()}:{os.getgid()}"
        except AttributeError:
            return "65534:65534"
    return raw


def build_docker_run_args(repo_dir: Path, config: BotConfig) -> list[str]:
    """Hardened docker run flags for the agent workspace container."""
    repo = str(repo_dir.resolve())
    args = [
        "--rm",
        "--workdir",
        WORKSPACE_IN_CONTAINER,
        "-v",
        f"{repo}:{WORKSPACE_IN_CONTAINER}",
        f"--network={config.sandbox_network}",
        "--security-opt",
        "no-new-privileges",
        "--cap-drop",
        "ALL",
        f"--memory={int(config.sandbox_memory_mb)}m",
        f"--cpus={float(config.sandbox_cpus)}",
        f"--pids-limit={int(config.sandbox_pids_limit)}",
    ]
    user = resolve_sandbox_user(config)
    if user:
        args.extend(["--user", user])
    if config.sandbox_read_only_root:
        args.extend(
            [
                "--read-only",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=256m",
                "--tmpfs",
                "/var/tmp:rw,noexec,nosuid,size=64m",
            ]
        )
    uv_path = shutil.which("uv")
    if uv_path:
        args.extend(["-v", f"{uv_path}:/usr/local/bin/uv:ro"])
    return args


def _docker_run_args(repo_dir: Path, *, network: str) -> list[str]:
    # Back-compat shim for older call sites / tests.
    return build_docker_run_args(
        repo_dir,
        BotConfig(sandbox_network=network),  # type: ignore[arg-type]
    )


def _docker_env(config: BotConfig) -> dict[str, str]:
    from issue_fix_bot.sandbox_policy import build_permission_profile, permission_env_vars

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
    env.update(permission_env_vars(build_permission_profile(config)))
    if config.sandbox_forward_proxy and config.sandbox_network != "none":
        for key in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "NO_PROXY",
            "http_proxy",
            "https_proxy",
            "no_proxy",
        ):
            value = os.environ.get(key)
            if value and not is_secret_env_key(key):
                env[key] = value
    return env


def sandbox_hardening_report(
    config: BotConfig,
    *,
    mode: ResolvedSandbox,
) -> dict[str, Any]:
    from issue_fix_bot.sandbox_policy import build_permission_profile

    profile = build_permission_profile(config)
    return {
        "mode": mode,
        "requested": config.sandbox,
        "image": config.sandbox_image if mode == "docker" else None,
        "network": config.sandbox_network if mode == "docker" else None,
        "memory_mb": config.sandbox_memory_mb if mode == "docker" else None,
        "cpus": config.sandbox_cpus if mode == "docker" else None,
        "pids_limit": config.sandbox_pids_limit if mode == "docker" else None,
        "read_only_root": config.sandbox_read_only_root if mode == "docker" else None,
        "forward_proxy": bool(config.sandbox_forward_proxy) if mode == "docker" else None,
        "user": resolve_sandbox_user(config) if mode == "docker" else None,
        "command_policy": profile.get("command_policy") or "blocklist",
        "permissions": profile,
        "defaults": {
            "network_default_deny": config.sandbox_network == "none",
            "cap_drop_all": mode == "docker",
            "no_new_privileges": mode == "docker",
            "non_root_user": bool(resolve_sandbox_user(config)) if mode == "docker" else False,
        },
    }


def create_environment(
    config: BotConfig, repo_dir: Path
) -> tuple[SandboxEnvironment, ResolvedSandbox]:
    from issue_fix_bot.sandbox_policy import (
        build_permission_profile,
        permission_env_vars,
        write_permission_profile,
    )

    mode = resolve_sandbox_mode(config)
    timeout = min(120, config.timeout_seconds)
    profile = build_permission_profile(config)
    write_permission_profile(repo_dir, profile)
    policy_env = permission_env_vars(profile)

    if mode == "local":
        merged_env = {**policy_env}
        return (
            SafeLocalEnvironment(
                cwd=str(repo_dir),
                timeout=timeout,
                env=merged_env,
                bot_config=config,
            ),
            mode,
        )

    (repo_dir / ".issue-fix-bot" / "home").mkdir(parents=True, exist_ok=True)
    environment = SafeDockerEnvironment(
        image=config.sandbox_image,
        cwd=WORKSPACE_IN_CONTAINER,
        timeout=timeout,
        env=_docker_env(config),
        forward_env=[],
        run_args=build_docker_run_args(repo_dir, config),
        container_timeout=f"{max(config.timeout_seconds // 60, 1)}m",
        bot_config=config,
    )
    return environment, mode
