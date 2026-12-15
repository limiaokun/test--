"""Local CLI backends: detection, command building and end-to-end agent runs."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from issue_fix_bot.agent_runner import run_agent
from issue_fix_bot.backends import (
    build_cli_command,
    clear_runtime_cache,
    detect_runtimes,
)
from issue_fix_bot.config import BotConfig
from issue_fix_bot.models import RunContext


def _write_fake_cli(tmp_path: Path, name: str = "claude") -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / name
    script.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ]; then echo "2.1.0 (fake)"; exit 0; fi\n'
        'echo "implemented the requested change"\n'
        'echo "hello from cli" > hello.txt\n'
        "exit 0\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return bin_dir


def _init_repo(tmp_path: Path) -> str:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.name", "tester"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "tester@example.com"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "README.md").write_text("demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _context(
    tmp_path: Path,
    *,
    mode: str = "fix",
    backend: str = "claude-code",
) -> RunContext:
    base_sha = _init_repo(tmp_path)
    return RunContext(
        repository="alice/demo",
        issue_number=1,
        issue_title="Fix the demo",
        issue_body="The demo is broken.",
        issue_comments=[],
        base_branch="main",
        base_sha=base_sha,
        triggered_by="alice",
        trigger_comment_id=1,
        model_name="deepseek/deepseek-chat",
        mode=mode,  # type: ignore[arg-type]
        config=BotConfig(
            agent_backend=backend,
            test_command=None,
            sandbox="local",
            timeout_seconds=120,
        ),
    )


def test_detect_runtimes_reports_api_and_missing_clis(tmp_path: Path) -> None:
    clear_runtime_cache()
    runtimes = detect_runtimes(env={"PATH": str(tmp_path)}, use_cache=False)
    by_id = {item.id: item for item in runtimes}
    assert by_id["api"].detected is True
    assert by_id["api"].runnable is True
    assert by_id["claude-code"].detected is False
    assert by_id["claude-code"].runnable is False
    clear_runtime_cache()


def test_detect_runtimes_finds_fake_claude(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path)
    clear_runtime_cache()
    runtimes = detect_runtimes(env={"PATH": str(bin_dir)}, use_cache=False)
    claude = next(item for item in runtimes if item.id == "claude-code")
    assert claude.detected is True
    assert claude.runnable is True
    assert claude.version and "2.1.0" in claude.version
    clear_runtime_cache()


def test_cli_command_uses_readonly_permission_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.delenv("ISSUE_FIX_BOT_AGENT_BACKEND", raising=False)
    clear_runtime_cache()
    context = _context(tmp_path, mode="explain")
    argv, display = build_cli_command(
        backend_id="claude-code", context=context, prompt="explain this"
    )
    assert "--permission-mode" in argv
    assert argv[argv.index("--permission-mode") + 1] == "plan"
    assert "explain this" in argv
    assert "<prompt>" in display
    clear_runtime_cache()


def test_run_agent_uses_cli_backend_and_collects_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.delenv("ISSUE_FIX_BOT_AGENT_BACKEND", raising=False)
    clear_runtime_cache()
    context = _context(tmp_path)
    output_dir = tmp_path / ".issue-fix-bot" / "out"

    result = run_agent(context, tmp_path, output_dir)

    assert result.status == "success", result.error
    assert result.backend == "claude-code"
    assert result.changed_files == ["hello.txt"]
    assert (output_dir / "changes.patch").is_file()
    assert (output_dir / "agent-result.json").is_file()
    assert "implemented the requested change" in result.submission
    clear_runtime_cache()


def test_run_agent_readonly_cli_rejects_worktree_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.delenv("ISSUE_FIX_BOT_AGENT_BACKEND", raising=False)
    clear_runtime_cache()
    context = _context(tmp_path, mode="explain")
    output_dir = tmp_path / ".issue-fix-bot" / "out"

    result = run_agent(context, tmp_path, output_dir)

    assert result.status == "failed"
    assert result.backend == "claude-code"
    assert result.error and "modified the working tree" in result.error
    clear_runtime_cache()
