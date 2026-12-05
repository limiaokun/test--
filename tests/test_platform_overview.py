"""Platform overview: task counts, cost rollups, tenant isolation."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.artifacts import artifacts_root, index_run_artifacts
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.overview import build_overview
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


def _settings(tmp_path: Path):
    db_path = default_db_path(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(db_path),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
        "ISSUE_FIX_BOT_APP_SLUG": "issue-fix-bot",
        "ISSUE_FIX_BOT_CONFIG_SECRET": "config-secret-for-tests-32b!!",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _user_session(store: PlatformStore, settings, *, login: str, github_id: int):
    user = store.upsert_user_from_github(
        {"id": github_id, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    headers = {"Cookie": cookie.split(";", 1)[0]}
    return user, tenant, headers


def _bind(store: PlatformStore, *, tenant_id: int, full_name: str) -> None:
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=11,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=11,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_task_with_cost(
    store: PlatformStore,
    *,
    tmp_path: Path,
    tenant_id: int,
    task_id: str,
    repository: str,
    mode: str,
    status: str,
    cost_usd: float,
    model_name: str,
) -> None:
    store.upsert_task(
        id=task_id,
        tenant_id=tenant_id,
        repository=repository,
        issue_number=1,
        issue_title="t",
        mode=mode,
        status=status,
        queue_job_id=task_id,
        delivery_id=None,
        attempts=1,
        max_attempts=3,
        last_error="boom" if status in {"failed", "dead"} else None,
        reason=f"dispatch {mode}",
        client_payload={},
    )
    art_dir = tmp_path / "run-out" / task_id
    art_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": "ok",
        "cost": {
            "cost_usd": cost_usd,
            "model_name": model_name,
            "api_calls": 2,
        },
        "model": model_name,
    }
    (art_dir / "agent-result.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    (art_dir / "cost-report.json").write_text(
        json.dumps(
            {
                "cost_usd": cost_usd,
                "model_name": model_name,
                "api_calls": 2,
            }
        ),
        encoding="utf-8",
    )
    index_run_artifacts(
        store,
        task_id=task_id,
        artifact_dir=art_dir,
        tenant_id=tenant_id,
        repo_root=tmp_path,
    )


def test_build_overview_aggregates_and_isolates(tmp_path: Path) -> None:
    settings, store, _env = _settings(tmp_path)
    _u1, t1, headers1 = _user_session(store, settings, login="alice", github_id=1)
    _u2, t2, headers2 = _user_session(store, settings, login="bob", github_id=2)
    _bind(store, tenant_id=t1.id, full_name="alice/demo")
    _bind(store, tenant_id=t2.id, full_name="bob/other")

    store.upsert_provider_config(
        tenant_id=t1.id,
        provider="deepseek",
        api_base_url=None,
        api_key_encrypted=None,
        model="deepseek-chat",
        fallback_models_json="[]",
        mode_models_json="{}",
        cost_limit=3.0,
        daily_cost_limit=1.0,
        max_steps=None,
        timeout_seconds=None,
    )

    _seed_task_with_cost(
        store,
        tmp_path=tmp_path,
        tenant_id=t1.id,
        task_id="task-a",
        repository="alice/demo",
        mode="fix",
        status="succeeded",
        cost_usd=0.4,
        model_name="deepseek-chat",
    )
    _seed_task_with_cost(
        store,
        tmp_path=tmp_path,
        tenant_id=t1.id,
        task_id="task-b",
        repository="alice/demo",
        mode="explain",
        status="failed",
        cost_usd=0.7,
        model_name="gpt-test",
    )
    _seed_task_with_cost(
        store,
        tmp_path=tmp_path,
        tenant_id=t2.id,
        task_id="task-c",
        repository="bob/other",
        mode="fix",
        status="succeeded",
        cost_usd=9.9,
        model_name="secret-model",
    )

    overview = build_overview(store, tenant_id=t1.id, repo_root=tmp_path)
    assert overview["repositories"]["enabled"] == 1
    assert overview["tasks"]["total"] == 2
    assert overview["tasks"]["failed"] == 1
    assert overview["tasks"]["succeeded"] == 1
    assert len(overview["tasks"]["recent_errors"]) == 1
    assert overview["costs"]["today_usd"] == 1.1
    assert overview["costs"]["over_daily_limit"] is True
    assert overview["costs"]["by_repository"][0]["repository"] == "alice/demo"
    modes = {r["mode"]: r["cost_usd"] for r in overview["costs"]["by_mode"]}
    assert modes["fix"] == 0.4
    assert modes["explain"] == 0.7
    models = {r["model"]: r["cost_usd"] for r in overview["costs"]["by_model"]}
    assert "secret-model" not in models
    assert models["gpt-test"] == 0.7

    resp = handle_platform_request(
        method="GET",
        path="/api/overview",
        headers=headers1,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body.decode("utf-8"))
    assert body["tasks"]["total"] == 2
    assert body["costs"]["today_usd"] == 1.1

    resp2 = handle_platform_request(
        method="GET",
        path="/api/overview",
        headers=headers2,
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp2 is not None and resp2.status == 200
    body2 = json.loads(resp2.body.decode("utf-8"))
    assert body2["tasks"]["total"] == 1
    assert body2["costs"]["today_usd"] == 9.9

    resp3 = handle_platform_request(
        method="GET",
        path="/api/overview",
        headers={},
        body=b"",
        settings=settings,
        store=store,
        repo_root=tmp_path,
    )
    assert resp3 is not None and resp3.status == 401

    root = artifacts_root(tmp_path)
    assert any(root.rglob("agent-result.json"))
