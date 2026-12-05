import os
import re
import subprocess
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath

import pathspec

from issue_fix_bot.config import BotConfig
from issue_fix_bot.process import get_secret_values, sanitize_text

_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:([/\\]|$)")
_UNC_RE = re.compile(r"^[/\\]{2}")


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
    if path is None or not str(path).strip():
        raise PathPolicyError(f"unsafe repository path: {path!r}")
    raw = str(path)
    if "\x00" in raw:
        raise PathPolicyError(f"unsafe repository path: {path!r}")
    normalized = raw.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized or normalized in {".", "/"}:
        raise PathPolicyError(f"unsafe repository path: {path!r}")
    if (
        normalized.startswith("~")
        or _WINDOWS_DRIVE_RE.match(normalized)
        or _UNC_RE.match(normalized)
        or PureWindowsPath(raw).is_absolute()
        or PureWindowsPath(normalized).is_absolute()
    ):
        raise PathPolicyError(f"unsafe repository path: {path!r}")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or ".." in pure.parts or any(part == "" for part in pure.parts):
        raise PathPolicyError(f"unsafe repository path: {path!r}")
    # Reject Windows alternate data streams and trailing dots/spaces oddities.
    for part in pure.parts:
        if ":" in part or part.endswith(" ") or part.endswith("."):
            raise PathPolicyError(f"unsafe repository path: {path!r}")
    return normalized


def _is_under_root(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def assert_path_within_repo(repo_dir: Path, rel_path: str) -> Path:
    """Ensure a repo-relative path cannot escape via traversal or symlinks."""
    normalized = normalize_repo_path(rel_path)
    root = repo_dir.resolve()
    parts = PurePosixPath(normalized).parts
    cursor = root
    try:
        for part in parts:
            cursor = cursor / part
            if cursor.is_symlink() or cursor.exists():
                resolved = cursor.resolve()
                if not _is_under_root(resolved, root):
                    raise PathPolicyError(
                        f"symlink escapes repository: {normalized} (at {part!r})"
                    )
                cursor = resolved
        candidate = (root.joinpath(*parts)).resolve()
        if not _is_under_root(candidate, root):
            raise PathPolicyError(f"path escapes repository: {normalized}")
        if candidate.exists() and candidate.is_file() and not candidate.is_symlink():
            if candidate.stat().st_nlink > 1:
                raise PathPolicyError(f"hardlink is not allowed: {normalized}")
    except PathPolicyError:
        raise
    except OSError as exc:
        raise PathPolicyError(f"unsafe repository path: {normalized}") from exc
    return candidate


def _forbidden_match(path: str, forbidden: pathspec.PathSpec) -> bool:
    if forbidden.match_file(path):
        return True
    # Case-insensitive guard for builtin / configured denylist bypasses.
    folded = path.casefold()
    if folded != path and forbidden.match_file(folded):
        return True
    return False


def validate_changed_paths(
    paths: list[str],
    config: BotConfig,
    *,
    repo_dir: Path | None = None,
) -> list[str]:
    normalized = [normalize_repo_path(path) for path in paths]
    forbidden = pathspec.PathSpec.from_lines(
        "gitwildmatch", [*BUILTIN_FORBIDDEN_PATTERNS, *config.forbidden_paths]
    )
    allowed = pathspec.PathSpec.from_lines("gitwildmatch", config.allowed_paths)
    for path in normalized:
        if _forbidden_match(path, forbidden):
            raise PathPolicyError(f"forbidden path was modified: {path}")
        if not allowed.match_file(path):
            raise PathPolicyError(f"path is not allowed: {path}")
        if repo_dir is not None:
            assert_path_within_repo(repo_dir, path)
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

    changed_files = validate_changed_paths(paths, config, repo_dir=repo_dir)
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


def list_worktree_changed_paths(repo_dir: Path) -> list[str]:
    """Paths changed vs HEAD, including untracked files (post-apply view)."""
    named = _git(repo_dir, "diff", "--name-only", "-z", "HEAD", check=False).stdout
    tracked = [os.fsdecode(item) for item in named.split(b"\0") if item]
    untracked_raw = _git(
        repo_dir,
        "ls-files",
        "--others",
        "--exclude-standard",
        "-z",
        check=False,
    ).stdout
    untracked = [os.fsdecode(item) for item in untracked_raw.split(b"\0") if item]
    # Preserve stable order: tracked first, then untracked.
    seen: set[str] = set()
    ordered: list[str] = []
    for path in [*tracked, *untracked]:
        if path in seen:
            continue
        seen.add(path)
        ordered.append(path)
    return ordered


def verify_applied_paths(
    repo_dir: Path,
    expected_paths: list[str],
    config: BotConfig,
) -> list[str]:
    """Re-validate worktree paths after apply to mitigate symlink TOCTOU races."""
    expected = validate_changed_paths(expected_paths, config, repo_dir=repo_dir)
    actual = list_worktree_changed_paths(repo_dir)
    if not actual:
        raise PathPolicyError("patch apply produced no visible worktree changes")
    actual_normalized = validate_changed_paths(actual, config, repo_dir=repo_dir)
    expected_set = set(expected)
    actual_set = set(actual_normalized)
    if actual_set != expected_set:
        raise PathPolicyError(
            "post-apply path set mismatch: "
            f"expected={sorted(expected_set)} actual={sorted(actual_set)}"
        )
    for path in actual_normalized:
        target = assert_path_within_repo(repo_dir, path)
        # Reject if a changed path is now a symlink escaping (assert already) or
        # if any parent became a symlink outside between inspect and apply.
        if target.is_symlink() and not _is_under_root(target, repo_dir):
            raise PathPolicyError(f"post-apply symlink escapes repository: {path}")
    return actual_normalized


def apply_patch(
    repo_dir: Path,
    patch_path: Path,
    *,
    config: BotConfig | None = None,
    expected_paths: list[str] | None = None,
) -> list[str] | None:
    # Pre-apply check against the on-disk tree.
    if expected_paths is not None and config is not None:
        validate_changed_paths(expected_paths, config, repo_dir=repo_dir)
    patch_file = str(Path(patch_path).resolve())
    check = _git(repo_dir, "apply", "--check", patch_file, check=False)
    if check.returncode != 0:
        detail = (check.stderr or check.stdout or b"").decode("utf-8", errors="replace")
        raise PatchError(f"patch failed --check: {detail.strip() or check.returncode}")
    applied = _git(repo_dir, "apply", patch_file, check=False)
    if applied.returncode != 0:
        detail = (applied.stderr or applied.stdout or b"").decode("utf-8", errors="replace")
        raise PatchError(f"patch failed to apply: {detail.strip() or applied.returncode}")
    if expected_paths is not None and config is not None:
        return verify_applied_paths(repo_dir, expected_paths, config)
    return None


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
