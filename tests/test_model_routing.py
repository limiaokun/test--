import pytest

from issue_fix_bot.config import BotConfig, ModeModels
from issue_fix_bot.model_routing import (
    is_retryable_model_error,
    resolve_model_candidates,
    resolve_primary_model,
)


def test_resolve_primary_prefers_mode_model() -> None:
    config = BotConfig(
        model="deepseek/deepseek-flash",
        mode_models=ModeModels(explain="deepseek/deepseek-chat"),
    )
    assert resolve_primary_model(config, "explain") == "deepseek/deepseek-chat"
    assert resolve_primary_model(config, "fix") == "deepseek/deepseek-flash"


def test_resolve_candidates_dedupes_fallbacks() -> None:
    config = BotConfig(
        model="deepseek/deepseek-flash",
        fallback_models=["deepseek/deepseek-chat", "deepseek/deepseek-flash"],
    )
    assert resolve_model_candidates(config, "fix") == [
        "deepseek/deepseek-flash",
        "deepseek/deepseek-chat",
    ]


def test_override_heads_candidate_chain() -> None:
    config = BotConfig(
        model="deepseek/deepseek-flash",
        fallback_models=["deepseek/deepseek-chat"],
    )
    assert resolve_model_candidates(config, "fix", override="openai/gpt-4o-mini") == [
        "openai/gpt-4o-mini",
        "deepseek/deepseek-chat",
    ]


@pytest.mark.parametrize(
    "exc",
    [
        RuntimeError("RateLimitError: 429"),
        ConnectionError("connection reset by peer"),
        TimeoutError("request timed out"),
    ],
)
def test_retryable_model_errors(exc: Exception) -> None:
    assert is_retryable_model_error(exc) is True


def test_non_retryable_model_errors() -> None:
    assert is_retryable_model_error(ValueError("bad prompt")) is False
    assert is_retryable_model_error(RuntimeError("AuthenticationError")) is False
