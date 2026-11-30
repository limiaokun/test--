import os

from issue_fix_bot.process import (
    normalize_no_proxy_env,
    sanitize_text,
    sanitized_env,
)


def test_normalize_no_proxy_removes_bracketed_ipv6(monkeypatch) -> None:
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,[::1],::1")
    normalize_no_proxy_env()
    assert "[::1]" not in os.environ["NO_PROXY"]
    assert "::1" in os.environ["NO_PROXY"]


def test_sanitized_env_removes_secrets(monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-secret-value")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test-token-value")
    monkeypatch.setenv("PATH", "C:/example/bin")
    env = sanitized_env()
    assert "DEEPSEEK_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env
    assert env["PATH"] == "C:/example/bin"


def test_sanitize_text_redacts_env_and_key_patterns(monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-secret-value")
    text = "key=sk-test-secret-value other=sk-1234567890abcdef token=ghp_1234567890abcdefghij"
    safe = sanitize_text(text)
    assert "sk-test-secret-value" not in safe
    assert "sk-1234567890abcdef" not in safe
    assert "ghp_1234567890abcdefghij" not in safe
    assert safe.count("[REDACTED]") == 3
