"""Platform bindings gate plan_dispatch / execute_dispatch."""

from __future__ import annotations

from pathlib import Path

from issue_fix_bot.dispatch import collect_fleet_status, execute_dispatch, plan_dispatch
from issue_fix_bot.github_app import GitHubAppCredentials, InstalledRepository
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.webhook import WebhookDecision


def _write_fleet(tmp_path: Path, text: str) -> Path:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    path = github / "issue-fix-bot.fleet.yml"
    path.write_text(text, encoding="utf-8")
    return path


def _platform_env(tmp_path: Path) -> dict[str, str]:
    return {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(tmp_path / "platform.sqlite3"),
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-secret",
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
    }


def _seed_binding(
    tmp_path: Path,
    *,
    full_name: str,
    installation_id: int = 99,
    enabled: bool = True,
) -> PlatformStore:
    env = _platform_env(tmp_path)
    store = PlatformStore(PlatformDB(Path(env["ISSUE_FIX_BOT_PLATFORM_DB"])))
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=installation_id,
        account_login="alice",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant.id,
        installation_id=installation_id,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=enabled,
    )
    return store


def test_plan_dispatch_falls_back_without_bindings(tmp_path: Path) -> None:
    _write_fleet(tmp_path, "require_allowlist: false\n")
    env = _platform_env(tmp_path)
    # Create empty platform DB (no bindings)
    PlatformStore(PlatformDB(Path(env["ISSUE_FIX_BOT_PLATFORM_DB"])))
    plan = plan_dispatch("owner/any", repo_root=tmp_path, env=env)
    assert plan.allowed
    assert "fleet" in plan.reason


def test_plan_dispatch_allowlist_only_bound(tmp_path: Path) -> None:
    _write_fleet(tmp_path, "require_allowlist: false\n")
    env = _platform_env(tmp_path)
    _seed_binding(tmp_path, full_name="owner/bound", installation_id=42)

    ok = plan_dispatch("owner/bound", repo_root=tmp_path, env=env)
    assert ok.allowed
    assert ok.installation_id == 42
    assert "platform" in ok.reason

    blocked = plan_dispatch("owner/other", repo_root=tmp_path, env=env)
    assert not blocked.allowed
    assert blocked.reason == "platform: not_bound"


def test_plan_dispatch_rejects_disabled_binding(tmp_path: Path) -> None:
    _write_fleet(tmp_path, "require_allowlist: false\n")
    env = _platform_env(tmp_path)
    _seed_binding(tmp_path, full_name="owner/off", enabled=False)

    plan = plan_dispatch("owner/off", repo_root=tmp_path, env=env)
    # allowlist not active when no enabled bindings
    assert plan.allowed

    _seed_binding(tmp_path, full_name="owner/on", enabled=True)
    disabled = plan_dispatch("owner/off", repo_root=tmp_path, env=env)
    assert not disabled.allowed
    assert disabled.reason == "platform: disabled"


def test_execute_dispatch_passes_installation_id(tmp_path: Path, monkeypatch) -> None:
    _write_fleet(tmp_path, "require_allowlist: false\n")
    env = _platform_env(tmp_path)
    _seed_binding(tmp_path, full_name="owner/repo", installation_id=777)

    seen: dict[str, object] = {}

    def fake_resolve(repository, env=None, **kwargs):
        seen["repository"] = repository
        seen["installation_id"] = kwargs.get("installation_id")
        return "token"

    class FakeClient:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, full_name: str) -> object:
            return object()

        def create_repository_dispatch(self, repo, *, event_type: str, client_payload: dict):
            seen["event"] = event_type

    monkeypatch.setattr(
        "issue_fix_bot.dispatch.resolve_token_for_repository",
        fake_resolve,
    )
    decision = WebhookDecision(
        should_dispatch=True,
        event_name="issue_comment",
        delivery_id="d1",
        repository="owner/repo",
        reason="dispatch fix",
        client_payload={"action": "created"},
    )
    result = execute_dispatch(
        decision,
        repo_root=tmp_path,
        client_factory=FakeClient,
        token_env=env,
    )
    assert result.dispatched
    assert seen["installation_id"] == 777


def test_collect_fleet_status_merges_bindings(tmp_path: Path, monkeypatch) -> None:
    _write_fleet(tmp_path, "require_allowlist: false\n")
    env = _platform_env(tmp_path)
    _seed_binding(tmp_path, full_name="owner/bound-only", installation_id=5)

    monkeypatch.setattr(
        "issue_fix_bot.dispatch.load_app_credentials_from_env",
        lambda env=None: GitHubAppCredentials(app_id=1, private_key="pem"),
    )
    monkeypatch.setattr(
        "issue_fix_bot.dispatch.resolve_token_for_repository",
        lambda repository, env=None, **kwargs: "token",
    )

    def fake_list(_creds):
        return [InstalledRepository("owner/installed", 1, False, "main")]

    report = collect_fleet_status(
        repo_root=tmp_path,
        include_costs=False,
        list_repos=fake_list,
        env=env,
    )
    assert report.platform_allowlist_active is True
    names = {row.repository: row for row in report.repositories}
    assert "owner/bound-only" in names
    assert names["owner/bound-only"].bound is True
    assert names["owner/bound-only"].enabled is True
    assert names["owner/installed"].bound is False
    assert names["owner/installed"].enabled is False
    assert names["owner/installed"].disabled_reason == "platform: not_bound"
