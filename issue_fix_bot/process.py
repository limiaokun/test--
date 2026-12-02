import os
import re
import shutil
import subprocess
from collections.abc import Mapping

SECRET_KEY_PATTERN = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)", re.IGNORECASE)
SECRET_VALUE_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
]

# WSL's bash.exe cannot execute native Windows paths like C:/.../python.exe.
# Normalize both separators and case explicitly so detection also works when
# classifying Windows paths on non-Windows hosts (e.g. in CI on Linux).
_WSL_BASH_SUFFIXES = (
    "/system32/bash.exe",
    "/windowsapps/bash.exe",
)


def _normalize_windows_path(path: str) -> str:
    return path.replace("\\", "/").lower()


def is_secret_env_key(key: str) -> bool:
    return bool(SECRET_KEY_PATTERN.search(key))


def _is_wsl_bash(path: str) -> bool:
    normalized = _normalize_windows_path(os.path.abspath(path))
    return any(normalized.endswith(suffix) for suffix in _WSL_BASH_SUFFIXES)


def windows_bash() -> str | None:
    """Return a Windows-native bash (Git Bash), never WSL's system32 bash."""
    candidates: list[str] = []
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        root = os.environ.get(key)
        if not root:
            continue
        if key == "LOCALAPPDATA":
            candidates.append(os.path.join(root, "Programs", "Git", "bin", "bash.exe"))
        else:
            candidates.append(os.path.join(root, "Git", "bin", "bash.exe"))
            candidates.append(os.path.join(root, "Git", "usr", "bin", "bash.exe"))

    which = shutil.which("bash")
    if which:
        candidates.append(which)

    seen: set[str] = set()
    for path in candidates:
        normalized = os.path.normcase(os.path.abspath(path))
        if normalized in seen or not os.path.isfile(path):
            continue
        seen.add(normalized)
        if _is_wsl_bash(path):
            continue
        return path
    return None


def shell_invocation(command: str) -> tuple[list[str] | str, bool]:
    if os.name == "nt":
        bash = windows_bash()
        if bash:
            return [bash, "-lc", command], False
    return command, True


def normalize_no_proxy_env() -> None:
    for key in ("NO_PROXY", "no_proxy"):
        value = os.environ.get(key)
        if value:
            entries = [item.strip() for item in value.split(",")]
            os.environ[key] = ",".join(item for item in entries if item != "[::1]")


def get_secret_values(env: Mapping[str, str] | None = None) -> list[str]:
    source = os.environ if env is None else env
    return [value for key, value in source.items() if is_secret_env_key(key) and len(value) >= 8]


def sanitized_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not is_secret_env_key(key)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update({key: value for key, value in extra.items() if not is_secret_env_key(key)})
    return env


def sanitize_text(text: str, secret_values: list[str] | None = None) -> str:
    for value in get_secret_values() if secret_values is None else secret_values:
        if value:
            text = text.replace(value, "[REDACTED]")
    for pattern in SECRET_VALUE_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def run_process(
    command: str,
    *,
    cwd: os.PathLike[str] | str,
    timeout: int,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    args, shell = shell_invocation(command)
    return subprocess.run(
        args,
        shell=shell,
        cwd=cwd,
        env=sanitized_env(env),
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    )
