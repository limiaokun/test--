"""EXE-020: Runtime Adapter bridges Agent Instance → queue / platform tasks."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.runtime_adapter import mode_for_role
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import JobQueue, QueueSettings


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
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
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


def test_mode_for_role() -> None:
    assert mode_for_role("coder") == "fix"
    assert mode_for_role("reviewer") == "review"
    assert mode_for_role("explainer") == "explain"
    assert mode_for_role("planner") == "explain"
    assert mode_for_role("tester") == "fix"


def test_execute_instance_enqueues_task(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, _ = store.create_development_plan(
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
    assert body["ok"] is True
    assert body["execution"]["status"] == "QUEUED"
    assert body["execution"]["mode"] == "fix"
    assert body["execution"]["repository"] == "alice/demo"
    assert body["execution"]["adapter"] == "issue_fix_bot.cli"
    assert body["instance"]["status"] == "RUNNING"
    assert body["task"]["id"] == body["execution"]["platform_task_id"]

    queue = JobQueue(
        QueueSettings(
            enabled=True,
            directory=tmp_path / ".issue-fix-bot" / "queue",
        )
    )
    job = queue.load(body["execution"]["queue_job_id"])
    assert job is not None
    assert job.repository == "alice/demo"
    assert job.client_payload.get("mode") == "fix"
    assert job.client_payload.get("agent_instance_id") == instance.id


def test_execute_requires_repository(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="explainer")
    assert tpl is not None
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="exp-1",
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
    assert resp is not None and resp.status == 409
    assert json.loads(resp.body)["error"] == "repository_required"


def test_orchestration_start_enqueues_ready(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind_repo(store, tenant_id=tenant.id, full_name="alice/demo")

    plan, _tasks, _decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Docs update",
        goal="Update documentation wording",
        tasks=[
            {
                "title": "Edit README",
                "acceptance": "README updated",
                "affected_paths": ["README.md"],
                "suggested_role": "explainer",
            }
        ],
    )
    created = handle_platform_request(
        method="POST",
        path="/api/orchestrations",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"plan_id": plan.id}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert created is not None and created.status == 200
    run_id = json.loads(created.body)["orchestration"]["id"]

    started = handle_platform_request(
        method="POST",
        path=f"/api/orchestrations/{run_id}/start",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert started is not None and started.status == 200
    body = json.loads(started.body)
    assert body["orchestration"]["status"] == "RUNNING"
    assert len(body["executions"]) >= 1
    assert body["executions"][0]["status"] == "QUEUED"
    assert body["executions"][0]["mode"] == "explain"

    detail = handle_platform_request(
        method="GET",
        path=f"/api/orchestrations/{run_id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert detail is not None and detail.status == 200
    detail_body = json.loads(detail.body)
    assert len(detail_body["executions"]) >= 1
    # B4: after scheduler dispatch, Assignment stays QUEUED until worker claim
    assert any(a["status"] == "QUEUED" for a in detail_body["assignments"])
