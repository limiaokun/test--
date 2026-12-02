from pathlib import Path

import pytest
from pydantic import ValidationError

from issue_fix_bot.fleet import (
    FleetConfig,
    RepoOverride,
    load_effective_bot_config,
    resolve_effective_bot_config,
)


def test_merge_applies_defaults_local_then_repo_settings() -> None:
    fleet = FleetConfig(
        defaults={"cost_limit": 1.0, "daily_cost_limit": 4.0},
        repositories={
            "owner/repo": RepoOverride(
                settings={"cost_limit": 5.0, "model": "fleet/model"},
            )
        },
    )
    effective = resolve_effective_bot_config(
        local_data={"cost_limit": 2.0, "model": "local/model"},
        fleet=fleet,
        repository="owner/repo",
    )
    assert effective.enabled
    assert effective.config.cost_limit == 5.0
    assert effective.config.daily_cost_limit == 4.0
    assert effective.config.model == "fleet/model"


def test_fleet_defaults_survive_when_local_omits_key() -> None:
    fleet = FleetConfig(defaults={"daily_cost_limit": 4.0})
    effective = resolve_effective_bot_config(
        local_data={"cost_limit": 2.0},
        fleet=fleet,
        repository="owner/repo",
    )
    assert effective.config.daily_cost_limit == 4.0
    assert effective.config.cost_limit == 2.0


def test_require_allowlist_disables_unknown_repo() -> None:
    fleet = FleetConfig(require_allowlist=True, repositories={"owner/a": RepoOverride()})
    effective = resolve_effective_bot_config(
        local_data={},
        fleet=fleet,
        repository="owner/b",
    )
    assert not effective.enabled
    assert "allowlist" in (effective.disabled_reason or "")


def test_explicit_disable() -> None:
    fleet = FleetConfig(
        repositories={"owner/repo": RepoOverride(enabled=False)},
    )
    effective = resolve_effective_bot_config(
        local_data={},
        fleet=fleet,
        repository="owner/repo",
    )
    assert not effective.enabled


def test_load_effective_without_fleet_uses_local(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir()
    (github / "issue-fix-bot.yml").write_text("cost_limit: 1.5\n", encoding="utf-8")
    effective = load_effective_bot_config(tmp_path, repository="owner/repo")
    assert effective.enabled
    assert effective.fleet_path is None
    assert effective.config.cost_limit == 1.5


def test_load_effective_with_fleet_file(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir()
    (github / "issue-fix-bot.yml").write_text("cost_limit: 2.0\n", encoding="utf-8")
    (github / "issue-fix-bot.fleet.yml").write_text(
        "defaults:\n  daily_cost_limit: 7.0\n"
        "repositories:\n  owner/repo:\n    settings:\n      cost_limit: 9.0\n",
        encoding="utf-8",
    )
    effective = load_effective_bot_config(tmp_path, repository="owner/repo")
    assert effective.enabled
    assert effective.config.cost_limit == 9.0
    assert effective.config.daily_cost_limit == 7.0


def test_rejects_invalid_repository_key() -> None:
    with pytest.raises(ValidationError):
        FleetConfig(repositories={"not-a-repo": RepoOverride()})
