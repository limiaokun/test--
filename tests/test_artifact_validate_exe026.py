"""EXE-026: patch / commit artifact validation."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from issue_fix_bot.artifact_validate import (
    ArtifactValidationError,
    assert_valid_patch,
    validate_commit_artifact,
    validate_execution_artifacts,
    validate_patch_artifact,
)
from issue_fix_bot.config import BotConfig
from issue_fix_bot.patch import generate_patch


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
    git(repo, "add", ".")
    git(repo, "commit", "-m", "initial")
    return repo


def test_validate_patch_artifact_ok(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    base = git(repo, "rev-parse", "HEAD").strip()
    (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    artifacts = tmp_path / "out"
    artifacts.mkdir()
    patch = artifacts / "changes.patch"
    changed = generate_patch(repo, patch, BotConfig(allowed_paths=["src/**"]))
    report = validate_patch_artifact(
        repo, patch, BotConfig(allowed_paths=["src/**"]), base_commit=base, expected_paths=changed
    )
    assert report.ok, report.to_dict()
    assert report.changed_files == ["src/app.py"]


def test_validate_patch_rejects_forbidden(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    workflow = repo / ".github" / "workflows" / "ci.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: x\n", encoding="utf-8")
    # Also change allowed path so generate_patch can succeed if we don't use policy yet —
    # craft a raw patch that touches forbidden path.
    patch = tmp_path / "bad.patch"
    patch.write_text(
        "diff --git a/.env b/.env\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/.env\n"
        "@@ -0,0 +1 @@\n"
        "+SECRET=1\n",
        encoding="utf-8",
    )
    report = validate_patch_artifact(repo, patch, BotConfig())
    assert not report.ok
    assert any(c.id == "patch.path_policy" and not c.ok for c in report.checks)


def test_validate_patch_detects_secrets(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    (repo / "src" / "app.py").write_text(
        'VALUE = 1\napi_key = "sk-abcdefghijklmnopqrstuvwxyz012345"\n',
        encoding="utf-8",
    )
    patch = tmp_path / "secret.patch"
    generate_patch(repo, patch, BotConfig(allowed_paths=["src/**"]))
    report = validate_patch_artifact(repo, patch, BotConfig(allowed_paths=["src/**"]))
    assert not report.ok
    assert any(c.id == "patch.no_secrets" and not c.ok for c in report.checks)


def test_validate_execution_artifacts_writes_report(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    base = git(repo, "rev-parse", "HEAD").strip()
    (repo / "src" / "app.py").write_text("VALUE = 9\n", encoding="utf-8")
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    generate_patch(repo, artifacts / "changes.patch", BotConfig(allowed_paths=["src/**"]))
    report = validate_execution_artifacts(
        repo_dir=repo,
        artifact_dir=artifacts,
        config=BotConfig(allowed_paths=["src/**"]),
        base_commit=base,
        require_patch=True,
    )
    assert report.ok, report.to_dict()
    saved = artifacts / "patch-validation.json"
    assert saved.is_file()
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["ok"] is True
    assert data["kind"] == "bundle"


def test_assert_valid_patch_raises(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    patch = tmp_path / "empty.patch"
    patch.write_text("", encoding="utf-8")
    with pytest.raises(ArtifactValidationError):
        assert_valid_patch(repo, patch, BotConfig())


def test_validate_commit_artifact(tmp_path: Path) -> None:
    repo = init_repo(tmp_path)
    base = git(repo, "rev-parse", "HEAD").strip()
    (repo / "src" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "fix app")
    report = validate_commit_artifact(
        repo,
        BotConfig(allowed_paths=["src/**"]),
        base_commit=base,
        expected_paths=["src/app.py"],
    )
    assert report.ok, report.to_dict()
    assert report.changed_files == ["src/app.py"]
