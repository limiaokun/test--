import os
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

import pathspec

from issue_fix_bot.config import BotConfig
from issue_fix_bot.process import get_secret_values, sanitize_text


class PatchError(RuntimeError):
    pass


class NoChangesError(PatchError):
    pass


class PathPolicyError(PatchError):
    pass


BUILTIN_FORBIDDEN_PATTERNS = [
    ".git/**",
    ".github/workflows/**",
    ".github/issue-fix-bot.yml",
    ".env",
    ".env.*",
]

GENERATED_PATH_PATTERNS = [
    ".issue-fix-bot/**",
    "artifacts/**",
    "**/__pycache__/**",
    "**/*.py[cod]",
    ".pytest_cache/**",
    ".ruff_cache/**",
    ".mypy_cache/**",
    ".coverage",
    "htmlcov/**",
    "node_modules/**",
    "dist/**",
    "build/**",
]


def _git(
    repo_dir: Path,
    *args: str,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        env=env,
        capture_output=True,
        check=check,
    )


def normalize_repo_path(path: str) -> str:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    pure = PurePosixPath(normalized)
    if not normalized or pure.is_absolute() or ".." in pure.parts:
        raise PathPolicyError(f"unsafe repository path: {path!r}")
    return normalized


def validate_changed_paths(paths: list[str], config: BotConfig) -> list[str]:
    normalized = [normalize_repo_path(path) for path in paths]
    forbidden = pathspec.PathSpec.from_lines(
        "gitwildmatch", [*BUILTIN_FORBIDDEN_PATTERNS, *config.forbidden_paths]
    )
    allowed = pathspec.PathSpec.from_lines("gitwildmatch", config.allowed_paths)
    for path in normalized:
        if forbidden.match_file(path):
            raise PathPolicyError(f"forbidden path was modified: {path}")
        if not allowed.match_file(path):
            raise PathPolicyError(f"path is not allowed: {path}")
    return normalized


def generate_patch(repo_dir: Path, output_path: Path, config: BotConfig) -> list[str]:
    _git(repo_dir, "add", "-A")
    raw_paths = _git(repo_dir, "diff", "--cached", "--name-only", "-z", "HEAD").stdout
    paths = [os.fsdecode(item) for item in raw_paths.split(b"\0") if item]
    generated = pathspec.PathSpec.from_lines("gitwildmatch", GENERATED_PATH_PATTERNS)
    generated_paths = [path for path in paths if generated.match_file(path)]
    if generated_paths:
        _git(repo_dir, "reset", "--", *generated_paths)
        paths = [path for path in paths if path not in generated_paths]
    if not paths:
        raise NoChangesError("agent did not change any files")

    changed_files = validate_changed_paths(paths, config)
    patch = _git(
        repo_dir,
        "diff",
        "--cached",
        "--binary",
        "--full-index",
        "--no-color",
        "HEAD",
    ).stdout
    if not patch:
        raise NoChangesError("generated patch is empty")
    if len(patch) > config.max_patch_bytes:
        raise PatchError(f"patch is too large: {len(patch)} bytes > {config.max_patch_bytes}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(patch)
    return changed_files


def inspect_patch_paths(repo_dir: Path, patch_path: Path) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="issue-fix-bot-index-") as temp_dir:
        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = str(Path(temp_dir) / "index")
        _git(repo_dir, "read-tree", "HEAD", env=env)
        _git(repo_dir, "apply", "--cached", "--check", str(patch_path), env=env)
        _git(repo_dir, "apply", "--cached", str(patch_path), env=env)
        raw_paths = _git(repo_dir, "diff", "--cached", "--name-only", "-z", env=env).stdout
    return [os.fsdecode(item) for item in raw_paths.split(b"\0") if item]


def apply_patch(repo_dir: Path, patch_path: Path) -> None:
    _git(repo_dir, "apply", "--check", str(patch_path))
    _git(repo_dir, "apply", str(patch_path))


def redact_secrets(data: object, secret_values: list[str] | None = None) -> object:
    if isinstance(data, str):
        return sanitize_text(data, secret_values)
    if isinstance(data, list):
        return [redact_secrets(item, secret_values) for item in data]
    if isinstance(data, dict):
        return {key: redact_secrets(value, secret_values) for key, value in data.items()}
    return data


def current_secret_values() -> list[str]:
    return get_secret_values()
