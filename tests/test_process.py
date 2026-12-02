import os
from pathlib import Path

from issue_fix_bot.process import (
    _is_wsl_bash,
    normalize_no_proxy_env,
    sanitize_text,
    sanitized_env,
    shell_invocation,
    windows_bash,
)


def test_normalize_no_proxy_removes_bracketed_ipv6(monkeypatch) -> None:
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1],::1")
    normalize_no_proxy_env()
    assert "[::1]" not in os.environ["NO_PROXY"]
    assert "::1" in os.environ["NO_PROXY"]


def test_sanitized_env_removes_secrets(monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-secret-value")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test-token-value")
    monkeypatch.setenv("deepseek_api_key", "lower-secret-value")
    monkeypatch.setenv("PATH", "C:/example/bin")
    env = sanitized_env()
    assert "DEEPSEEK_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env
    assert "deepseek_api_key" not in env
    assert env["PATH"] == "C:/example/bin"


def test_sanitize_text_redacts_env_and_key_patterns(monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-secret-value")
    monkeypatch.setenv("deepseek_api_key", "lower-secret-value")
    text = (
        "key=sk-test-secret-value other=sk-1234567890abcdef token=ghp_1234567890abcdefghij "
        "lower=lower-secret-value pat=github_pat_1234567890abcdefghij"
    )
    safe = sanitize_text(text)
    assert "sk-test-secret-value" not in safe
    assert "sk-1234567890abcdef" not in safe
    assert "ghp_1234567890abcdefghij" not in safe
    assert "lower-secret-value" not in safe
    assert "github_pat_1234567890abcdefghij" not in safe
    assert safe.count("[REDACTED]") == 5


def test_is_wsl_bash_detects_system_launchers() -> None:
    assert _is_wsl_bash(r"C:\Windows\System32\bash.exe")
    assert _is_wsl_bash(r"C:\Users\me\AppData\Local\Microsoft\WindowsApps\bash.exe")
    assert not _is_wsl_bash(r"C:\Program Files\Git\bin\bash.exe")


def test_windows_bash_skips_wsl_and_prefers_git_bash(
    tmp_path: Path, monkeypatch
) -> None:
    git_bash = tmp_path / "Git" / "bin" / "bash.exe"
    git_bash.parent.mkdir(parents=True)
    git_bash.write_text("", encoding="utf-8")
    wsl_bash = tmp_path / "System32" / "bash.exe"
    wsl_bash.parent.mkdir(parents=True)
    wsl_bash.write_text("", encoding="utf-8")

    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(
        "issue_fix_bot.process.shutil.which",
        lambda _name: str(wsl_bash),
    )

    chosen = windows_bash()
    assert chosen == str(git_bash)
    assert not _is_wsl_bash(chosen)


def test_shell_invocation_uses_native_bash_on_windows(monkeypatch) -> None:
    monkeypatch.setattr("issue_fix_bot.process.os.name", "nt")
    monkeypatch.setattr(
        "issue_fix_bot.process.windows_bash",
        lambda: r"C:\Program Files\Git\bin\bash.exe",
    )
    args, shell = shell_invocation("echo hi")
    assert shell is False
    assert args == [r"C:\Program Files\Git\bin\bash.exe", "-lc", "echo hi"]


def test_shell_invocation_falls_back_to_cmd_without_native_bash(monkeypatch) -> None:
    monkeypatch.setattr("issue_fix_bot.process.os.name", "nt")
    monkeypatch.setattr("issue_fix_bot.process.windows_bash", lambda: None)
    args, shell = shell_invocation("echo hi")
    assert shell is True
    assert args == "echo hi"
