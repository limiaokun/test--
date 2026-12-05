"""P9 COST: usage ledger + daily budget hard stop."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.cost_manager import (
    evaluate_budget,
    record_usage,
)
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\n"
        "queue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )


def _settings(tmp_path: Path):
    _write_fleet(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_CONFIG_SECRET": "config-secret-for-tests-32b!!",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def test_usage_ledger_and_budget_gate(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)

    store.upsert_provider_config(
        tenant_id=tenant.id,
        provider="deepseek",
        model="deepseek/deepseek-chat",
        daily_cost_limit=1.0,
    )

    record_usage(
        store,
        tenant_id=tenant.id,
        cost_usd=0.4,
        api_calls=3,
        model_name="deepseek/deepseek-chat",
        mode="fix",
        repository="alice/demo",
        task_id="task_a",
        attempt_id=1,
        source="artifact",
    )
    record_usage(
        store,
        tenant_id=tenant.id,
        cost_usd=0.7,
        api_calls=5,
        model_name="deepseek/deepseek-chat",
        mode="fix",
        repository="alice/demo",
        task_id="task_b",
        attempt_id=1,
        source="artifact",
    )

    decision = evaluate_budget(store, tenant_id=tenant.id)
    assert decision.allowed is False
    assert decision.hard_stop is True
    assert decision.today_usd >= 1.0

    report = handle_platform_request(
        method="GET",
        path="/api/costs",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert report is not None and report.status == 200
    body = json.loads(report.body)
    assert body["over_daily_limit"] is True
    assert body["hard_stop"] is True
    assert len(body["recent"]) >= 2

    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    project = store.ensure_default_project(tenant.id)
    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=11,
        account_login="alice",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant.id,
        installation_id=11,
        full_name="alice/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="coder-budget",
        project_id=project.id,
        created_by=user.id,
    )
    blocked = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert blocked is not None and blocked.status == 409
    assert json.loads(blocked.body)["error"] == "budget_exceeded"
