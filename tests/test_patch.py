import subprocess
from pathlib import Path

import pytest

from issue_fix_bot.config import BotConfig
from issue_fix_bot.patch import (
    NoChangesError,
    PathPolicyError,
    generate_patch,
    inspect_patch_paths,
    redact_secrets,
    validate_changed_paths,
)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init")
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.com")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "README.md").write_text("initial\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")
    return repo


def test_generate_and_inspect_patch(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    patch_path = tmp_path / "changes.patch"

    changed = generate_patch(repo, patch_path, BotConfig())

    assert changed == ["src/app.py"]
    assert "VALUE = 2" in patch_path.read_text(encoding="utf-8")
    assert inspect_patch_paths(repo, patch_path) == ["src/app.py"]


def test_excludes_generated_cache_files(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    cache_file = repo / "src" / "__pycache__" / "app.cpython-311.pyc"
    cache_file.parent.mkdir()
    cache_file.write_bytes(b"generated")
    pytest_cache = repo / ".pytest_cache" / "v" / "cache"
    pytest_cache.parent.mkdir(parents=True)
    pytest_cache.write_text("generated", encoding="utf-8")
    patch_path = tmp_path / "changes.patch"

    changed = generate_patch(repo, patch_path, BotConfig())

    assert changed == ["src/app.py"]
    assert inspect_patch_paths(repo, patch_path) == ["src/app.py"]


def test_rejects_forbidden_paths(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    workflow = repo / ".github" / "workflows" / "ci.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: CI\n", encoding="utf-8")

    with pytest.raises(PathPolicyError, match="forbidden path"):
        generate_patch(repo, tmp_path / "changes.patch", BotConfig())


def test_rejects_paths_outside_allowlist(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    (repo / "README.md").write_text("changed\n", encoding="utf-8")
    config = BotConfig(allowed_paths=["src/**"])

    with pytest.raises(PathPolicyError, match="not allowed"):
        generate_patch(repo, tmp_path / "changes.patch", config)


def test_rejects_empty_patch(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    with pytest.raises(NoChangesError):
        generate_patch(repo, tmp_path / "changes.patch", BotConfig())


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        ".github/issue-fix-bot.yml",
        ".github/workflows/ci.yml",
    ],
)
def test_builtin_forbidden_paths_are_rejected(path: str) -> None:
    with pytest.raises(PathPolicyError, match="forbidden path"):
        validate_changed_paths([path], BotConfig())


def test_custom_forbidden_path_is_rejected() -> None:
    config = BotConfig(forbidden_paths=["secrets/**"])

    with pytest.raises(PathPolicyError, match="forbidden path"):
        validate_changed_paths(["secrets/api-key.txt"], config)


@pytest.mark.parametrize("path", ["../outside.py", "/absolute.py", "src/../../outside.py"])
def test_unsafe_paths_are_rejected(path: str) -> None:
    with pytest.raises(PathPolicyError, match="unsafe repository path"):
        validate_changed_paths([path], BotConfig())


def test_redact_secrets_handles_nested_data(monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "super-secret-value")
    data = {"steps": [{"output": "super-secret-value"}], "token": "ghp_1234567890abcdefghij"}

    redacted = redact_secrets(data)

    assert redacted == {
        "steps": [{"output": "[REDACTED]"}],
        "token": "[REDACTED]",
    }
