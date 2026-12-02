from pathlib import Path

import pytest
from pydantic import ValidationError

from issue_fix_bot.config import BotConfig, load_bot_config


def test_missing_config_uses_defaults(tmp_path: Path) -> None:
    config = load_bot_config(tmp_path / "missing.yml")
    assert config.allowed_paths == ["**"]
    assert ".github/workflows/**" in config.forbidden_paths
    assert config.max_steps == 30
    assert config.cost_limit == 3.0
    assert config.daily_cost_limit == 10.0
    assert config.sandbox == "auto"
    assert config.sandbox_image == "issue-fix-bot-sandbox:ci"


def test_allows_disabling_daily_cost_limit(tmp_path: Path) -> None:
    path = tmp_path / "bot.yml"
    path.write_text("daily_cost_limit: null\n", encoding="utf-8")
    config = load_bot_config(path)
    assert config.daily_cost_limit is None


def test_loads_fallback_and_mode_models(tmp_path: Path) -> None:
    path = tmp_path / "bot.yml"
    path.write_text(
        "model: deepseek/deepseek-flash\n"
        "fallback_models:\n"
        "  - deepseek/deepseek-chat\n"
        "mode_models:\n"
        "  explain: deepseek/deepseek-chat\n",
        encoding="utf-8",
    )
    config = load_bot_config(path)
    assert config.fallback_models == ["deepseek/deepseek-chat"]
    assert config.mode_models.explain == "deepseek/deepseek-chat"


def test_rejects_empty_fallback_models() -> None:
    with pytest.raises(ValidationError):
        BotConfig(fallback_models=[""])


def test_loads_yaml_config(tmp_path: Path) -> None:
    path = tmp_path / "bot.yml"
    path.write_text(
        "model: deepseek/deepseek-flash\ntest_command: uv run pytest\nallowed_paths:\n  - src/**\n",
        encoding="utf-8",
    )
    config = load_bot_config(path)
    assert config.model == "deepseek/deepseek-flash"
    assert config.test_command == "uv run pytest"
    assert config.allowed_paths == ["src/**"]


def test_rejects_unknown_config_keys(tmp_path: Path) -> None:
    path = tmp_path / "bot.yml"
    path.write_text("unknown_option: true\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_bot_config(path)


def test_rejects_empty_allowed_paths() -> None:
    with pytest.raises(ValidationError):
        BotConfig(allowed_paths=[])
