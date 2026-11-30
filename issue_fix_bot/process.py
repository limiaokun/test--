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


def is_secret_env_key(key: str) -> bool:
    return bool(SECRET_KEY_PATTERN.search(key))


def shell_invocation(command: str) -> tuple[list[str] | str, bool]:
    if os.name == "nt":
        bash = shutil.which("bash")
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
