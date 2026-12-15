"""P7: Sandbox instances + Integration runs."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\nqueue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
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
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store, login: str = "alice"):
    user = store.upsert_user_from_github(
        {"id": 1, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600)
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def _bind_repo(store: PlatformStore, *, tenant_id: int, full_name: str):
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=11,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    return store.bind_repository(
        tenant_id=tenant_id,
        installation_id=11,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def test_execute_allocates_sandbox(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _tasks, _decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Docs wording polish",
        goal="documentation only",
        tasks=[
            {
                "title": "Edit README",
                "affected_paths": ["README.md"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert plan.status == "READY"

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="coder-1",
        project_id=project.id,
        plan_id=plan.id,
        created_by=user.id,
    )
    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body)
    assert body["sandbox"] is not None
    assert body["sandbox"]["status"] in {"ALLOCATED", "READY"}
    assert body["sandbox"]["agent_execution_id"] == body["execution"]["id"]
    assert body["sandbox"]["lease_id"]
    assert body["sandbox"]["workspace_path"]
    assert body["sandbox"]["hardening"].get("independent_workspace") is True

    listed = handle_platform_request(
        method="GET",
        path="/api/sandboxes",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert listed is not None and listed.status == 200
    sandboxes = json.loads(listed.body)["sandboxes"]
    assert len(sandboxes) >= 1


def test_integration_collect_and_lifecycle(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")

    plan, _tasks, _decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Fix typo",
        goal="Fix docs typo",
        tasks=[
            {
                "title": "Edit README",
                "acceptance": "README updated",
                "affected_paths": ["README.md"],
                "suggested_role": "coder",
            }
        ],
    )
    created_orch = handle_platform_request(
        method="POST",
        path="/api/orchestrations",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"plan_id": plan.id}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert created_orch is not None and created_orch.status == 200
    orch_id = json.loads(created_orch.body)["orchestration"]["id"]

    started = handle_platform_request(
        method="POST",
        path=f"/api/orchestrations/{orch_id}/start",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert started is not None and started.status == 200
    assert len(json.loads(started.body)["executions"]) >= 1

    created = handle_platform_request(
        method="POST",
        path="/api/integrations",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"orchestration_run_id": orch_id}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert created is not None and created.status == 200
    integ = json.loads(created.body)["integration"]
    assert integ["status"] == "CREATED"
    run_id = integ["id"]

    collected = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/collect",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert collected is not None and collected.status == 200
    body = json.loads(collected.body)
    assert body["created"] >= 1
    assert any(p["status"] in {"PENDING", "SKIPPED", "REJECTED"} for p in body["patches"])

    started_int = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/start",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert started_int is not None and started_int.status == 200
    assert json.loads(started_int.body)["integration"]["status"] == "RUNNING"

    done = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/complete",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"result_summary": "ok"}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert done is not None and done.status == 200
    assert json.loads(done.body)["integration"]["status"] == "SUCCEEDED"
