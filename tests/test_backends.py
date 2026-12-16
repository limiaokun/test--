"""Local CLI backends: detection, command building and end-to-end agent runs."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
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

_FAKE_CLI = """\
import sys
from pathlib import Path

if "--version" in sys.argv:
    print("2.1.0 (fake)")
    raise SystemExit(0)
if len(sys.argv) > 1 and sys.argv[1] in {"auth", "login", "status"}:
    print(__AUTH_OUTPUT__)
    raise SystemExit(0)

prompt = sys.stdin.read() if not sys.stdin.isatty() else ""
if "Fix the demo" in prompt or "explain this" in prompt:
    print("prompt received via stdin")
else:
    print("prompt missing from stdin")
print("implemented the requested change")
Path("hello.txt").write_text("hello from cli\\n", encoding="utf-8")
raise SystemExit(0)
"""


def _write_fake_cli(
    tmp_path: Path,
    name: str = "claude",
    auth_output: str = '{"loggedIn": true, "authMethod": "test"}',
) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    source = _FAKE_CLI.replace("__AUTH_OUTPUT__", repr(auth_output))
    if os.name == "nt":
        wrapper = bin_dir / f"{name}.py"
        wrapper.write_text(source, encoding="utf-8")
        launcher = bin_dir / f"{name}.cmd"
        launcher.write_text(
            f'@echo off\r\n"{sys.executable}" "%~dp0{name}.py" %*\r\n',
            encoding="utf-8",
        )
    else:
        script = bin_dir / name
        script.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8")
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
    backend_command: str | None = None,
    backend_args: list[str] | None = None,
    backend_model: str | None = None,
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
            backend_command=backend_command,
            backend_args=backend_args or [],
            backend_model=backend_model,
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


def test_detect_runtimes_finds_fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    invocation = build_cli_command(backend_id="claude-code", context=context, prompt="explain this")
    argv = invocation.argv
    assert "--permission-mode" in argv
    assert argv[argv.index("--permission-mode") + 1] == "plan"
    assert "explain this" not in argv
    assert invocation.stdin_text == "explain this"
    assert "<stdin>" in invocation.display
    clear_runtime_cache()


def test_cli_command_keeps_prompt_out_of_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.delenv("ISSUE_FIX_BOT_AGENT_BACKEND", raising=False)
    clear_runtime_cache()
    context = _context(tmp_path)
    prompt = "Fix the demo & echo INJECTED"

    invocation = build_cli_command(backend_id="claude-code", context=context, prompt=prompt)

    assert all(prompt not in arg for arg in invocation.argv)
    assert invocation.stdin_text == prompt
    assert invocation.display[-1] == "<stdin>"
    clear_runtime_cache()


def test_cli_command_uses_custom_command_without_path_detection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path)
    launcher = bin_dir / ("claude.cmd" if os.name == "nt" else "claude")
    context = _context(tmp_path, backend_command=str(launcher))
    monkeypatch.setenv("PATH", str(tmp_path / "empty-path"))
    clear_runtime_cache()

    invocation = build_cli_command(backend_id="claude-code", context=context, prompt="explain this")

    assert Path(invocation.argv[0]).resolve() == launcher.resolve()
    assert invocation.stdin_text == "explain this"
    clear_runtime_cache()


def test_cli_command_rejects_prompt_argv_for_windows_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name != "nt":
        pytest.skip("Windows batch launchers only exist on Windows")
    bin_dir = _write_fake_cli(tmp_path)
    launcher = bin_dir / "claude.cmd"
    context = _context(
        tmp_path,
        backend_command=str(launcher),
        backend_args=["--print", "{prompt}"],
    )
    monkeypatch.setenv("PATH", str(bin_dir))
    clear_runtime_cache()

    with pytest.raises(RuntimeError, match="stdin"):
        build_cli_command(backend_id="claude-code", context=context, prompt="Fix the demo")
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
    assert "prompt received via stdin" in result.submission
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


def test_cli_backend_skips_collect_only_without_api_keys() -> None:
    from issue_fix_bot.platform.execution_runner import _should_collect_only

    assert (
        _should_collect_only(
            {"agent_backend": "claude-code"},
            {},
            backend_id="claude-code",
        )
        is False
    )
    assert (
        _should_collect_only(
            {"collect_only": True},
            {},
            backend_id="claude-code",
        )
        is True
    )
    assert _should_collect_only({}, {}, backend_id="api") is True


def test_backend_env_allowlist_passes_explicit_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from issue_fix_bot.backends.cli_runner import _backend_env

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key-value")
    monkeypatch.setenv("UNRELATED_API_KEY", "should-not-pass")
    config = BotConfig(
        agent_backend="deepseek-harness",
        backend_env_allowlist=["DEEPSEEK_API_KEY"],
    )
    env = _backend_env(config)
    assert env["DEEPSEEK_API_KEY"] == "test-key-value"
    assert "UNRELATED_API_KEY" not in env


def test_deepseek_harness_command_uses_headless_and_stdin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    launcher = bin_dir / "dsh"
    launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    context = _context(tmp_path, backend="deepseek-harness", backend_command=str(launcher))
    monkeypatch.setenv("PATH", str(bin_dir))
    clear_runtime_cache()
    invocation = build_cli_command(
        backend_id="deepseek-harness",
        context=context,
        prompt="create hello",
    )
    assert "--profile" in invocation.argv
    assert "headless" in invocation.argv
    assert "--permission-mode" not in invocation.argv
    assert invocation.stdin_text == "create hello"
    from issue_fix_bot.backends.cli_runner import _backend_env
    from issue_fix_bot.backends.registry import SPEC_BY_ID

    env = _backend_env(
        context.config,
        spec=SPEC_BY_ID["deepseek-harness"],
        mode_key="readonly",
    )
    assert env["DSH_PERMISSION_MODE"] == "read-only"
    clear_runtime_cache()


def test_detect_runtimes_reports_not_logged_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path, name="codex", auth_output="Not logged in")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    clear_runtime_cache()
    runtimes = detect_runtimes(env={"PATH": str(bin_dir)}, use_cache=False)
    descriptor = next(item for item in runtimes if item.id == "codex")
    assert descriptor.detected is True
    assert descriptor.runnable is True
    assert descriptor.authenticated is False
    assert descriptor.auth_hint and "codex login" in descriptor.auth_hint
    clear_runtime_cache()


def test_codex_backend_model_is_forwarded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = _write_fake_cli(tmp_path, name="codex")
    context = _context(
        tmp_path,
        backend="codex",
        backend_model="gpt-5.1-codex",
    )
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    clear_runtime_cache()
    invocation = build_cli_command(backend_id="codex", context=context, prompt="fix it")
    assert "--model" in invocation.argv
    assert invocation.argv[invocation.argv.index("--model") + 1] == "gpt-5.1-codex"
    clear_runtime_cache()


def test_codex_model_catalog_auto_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from issue_fix_bot.backends.codex_models import pick_codex_model

    class _Completed:
        returncode = 0
        stderr = ""
        stdout = json.dumps(
            {
                "models": [
                    {
                        "slug": "gpt-low-priority",
                        "display_name": "Low",
                        "visibility": "list",
                        "supported_in_api": True,
                        "priority": 9,
                    },
                    {
                        "slug": "gpt-default",
                        "display_name": "Default",
                        "visibility": "list",
                        "supported_in_api": True,
                        "priority": 1,
                    },
                    {
                        "slug": "hidden-model",
                        "display_name": "Hidden",
                        "visibility": "hide",
                        "supported_in_api": True,
                        "priority": 0,
                    },
                ]
            }
        )

    monkeypatch.setattr(
        "issue_fix_bot.backends.codex_models.subprocess.run",
        lambda *args, **kwargs: _Completed(),
    )
    assert pick_codex_model("codex") == "gpt-default"


def test_codex_backend_model_auto_is_resolved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path, name="codex")
    context = _context(tmp_path, backend="codex", backend_model="auto")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(
        "issue_fix_bot.backends.cli_runner.pick_codex_model",
        lambda executable, env=None: "gpt-auto-selected",
    )
    clear_runtime_cache()
    invocation = build_cli_command(backend_id="codex", context=context, prompt="fix it")
    assert invocation.argv[invocation.argv.index("--model") + 1] == "gpt-auto-selected"
    clear_runtime_cache()


def test_detect_runtimes_recognizes_codex_api_key_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = _write_fake_cli(tmp_path, name="codex", auth_output="API key configured")
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    clear_runtime_cache()
    runtimes = detect_runtimes(env={"PATH": str(bin_dir)}, use_cache=False)
    descriptor = next(item for item in runtimes if item.id == "codex")
    assert descriptor.detected is True
    assert descriptor.authenticated is True
    clear_runtime_cache()


def test_backend_model_env_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = _write_fake_cli(tmp_path, name="codex")
    context = _context(tmp_path, backend="codex")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("ISSUE_FIX_BOT_BACKEND_MODEL", "gpt-env-selected")
    clear_runtime_cache()
    invocation = build_cli_command(backend_id="codex", context=context, prompt="fix it")
    assert invocation.argv[invocation.argv.index("--model") + 1] == "gpt-env-selected"
    clear_runtime_cache()


def test_backend_env_can_clear_proxy_for_local_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from issue_fix_bot.backends.cli_runner import _backend_env

    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    config = BotConfig(
        agent_backend="codex",
        backend_clear_proxy=True,
    )
    env = _backend_env(config)
    assert "HTTP_PROXY" not in env
    assert "HTTPS_PROXY" not in env
    assert "localhost" in env["NO_PROXY"]
    assert "127.0.0.1" in env["NO_PROXY"]
