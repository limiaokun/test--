from pathlib import Path

import pytest

from issue_fix_bot.dispatch import (
    DispatchPlan,
    collect_fleet_status,
    execute_dispatch,
    plan_dispatch,
)
from issue_fix_bot.github_app import GitHubAppCredentials, InstalledRepository
from issue_fix_bot.webhook import WebhookDecision


@pytest.fixture(autouse=True)
def _disable_platform_bindings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fleet-only tests should not pick up a developer platform SQLite allowlist."""
    monkeypatch.setattr(
        "issue_fix_bot.dispatch.open_platform_store",
        lambda repo_root, env=None: None,
    )
    monkeypatch.setattr(
        "issue_fix_bot.dispatch.platform_allowlist_active",
        lambda repo_root, env=None, store=None: False,
    )
    monkeypatch.setattr(
        "issue_fix_bot.dispatch.list_all_enabled_bindings",
        lambda store: [],
    )


def _write_fleet(tmp_path: Path, text: str) -> Path:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    path = github / "issue-fix-bot.fleet.yml"
    path.write_text(text, encoding="utf-8")
    return path


def test_plan_dispatch_blocks_disabled_repo(tmp_path: Path) -> None:
    _write_fleet(
        tmp_path,
        "repositories:\n  owner/off:\n    enabled: false\n",
    )
    plan = plan_dispatch("owner/off", repo_root=tmp_path)
    assert not plan.allowed
    assert "disabled" in plan.reason


def test_plan_dispatch_allows_enabled_repo(tmp_path: Path) -> None:
    _write_fleet(
        tmp_path,
        "repositories:\n  owner/on:\n    enabled: true\n",
    )
    plan = plan_dispatch("owner/on", repo_root=tmp_path)
    assert plan.allowed


def test_execute_dispatch_respects_fleet_and_dry_run(tmp_path: Path) -> None:
    _write_fleet(
        tmp_path,
        "require_allowlist: true\nrepositories:\n  owner/repo:\n    enabled: true\n",
    )
    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id="d1",
        repository="owner/repo",
        reason="dispatch fix",
        client_payload={"action": "created"},
    )
    result = execute_dispatch(decision, repo_root=tmp_path, dry_run=True)
    assert not result.dispatched
    assert result.dry_run
    assert "dry-run" in result.reason


def test_execute_dispatch_skips_disabled(tmp_path: Path) -> None:
    _write_fleet(
        tmp_path,
        "repositories:\n  owner/repo:\n    enabled: false\n",
    )
    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id="d1",
        repository="owner/repo",
        reason="dispatch fix",
        client_payload={"action": "created"},
    )
    result = execute_dispatch(decision, repo_root=tmp_path, dry_run=False)
    assert not result.dispatched
    assert "disabled" in result.reason


def test_execute_dispatch_calls_client(tmp_path: Path, monkeypatch) -> None:
    _write_fleet(tmp_path, "require_allowlist: false\n")
    calls: list[tuple[str, dict]] = []

    class FakeRepo:
        pass

    class FakeClient:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, full_name: str) -> FakeRepo:
            assert full_name == "owner/repo"
            return FakeRepo()

        def create_repository_dispatch(self, repo, *, event_type: str, client_payload: dict):
            calls.append((event_type, client_payload))

    monkeypatch.setattr(
        "issue_fix_bot.dispatch.resolve_token_for_repository",
        lambda repository, env=None, **kwargs: "token",
    )
    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id="d1",
        repository="owner/repo",
        reason="dispatch fix",
        client_payload={"action": "created", "issue": {"number": 1}},
    )
    result = execute_dispatch(
        decision,
        repo_root=tmp_path,
        client_factory=FakeClient,
    )
    assert result.dispatched
    assert calls == [("issue-fix-bot", {"action": "created", "issue": {"number": 1}})]


def test_collect_fleet_status(tmp_path: Path, monkeypatch) -> None:
    _write_fleet(
        tmp_path,
        "fleet_daily_cost_limit: 20.0\n"
        "repositories:\n  owner/a:\n    enabled: true\n  owner/b:\n    enabled: false\n",
    )
    monkeypatch.setattr(
        "issue_fix_bot.dispatch.load_app_credentials_from_env",
        lambda env=None: GitHubAppCredentials(app_id=1, private_key="pem"),
    )

    def fake_list(_creds):
        return [
            InstalledRepository("owner/a", 1, False, "main"),
            InstalledRepository("owner/b", 1, True, "main"),
        ]

    class FakeClient:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, full_name: str) -> object:
            return object()

        def list_cost_ledger_comments(
            self, repo: object, *, limit: int = 200, create_if_missing: bool = True
        ) -> list[str]:
            return []

    monkeypatch.setattr(
        "issue_fix_bot.dispatch.resolve_token_for_repository",
        lambda repository, env=None, **kwargs: "token",
    )
    report = collect_fleet_status(
        repo_root=tmp_path,
        include_costs=True,
        client_factory=FakeClient,
        list_repos=fake_list,
    )
    assert report.enabled_count == 1
    assert report.disabled_count == 1
    assert report.fleet_daily_cost_limit == 20.0
    assert report.repositories[0].repository == "owner/a"
    assert report.repositories[0].enabled is True
    assert report.repositories[1].enabled is False


def test_plan_dispatch_type() -> None:
    plan = DispatchPlan(repository="a/b", allowed=True, reason="ok")
    assert plan.allowed
