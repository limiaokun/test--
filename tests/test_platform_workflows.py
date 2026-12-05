"""P8 Workflow Engine: materialize from orchestration + step transitions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.workflow_manager import validate_workflow_schema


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


def _create_orchestration(tmp_path: Path):
    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    plan, _tasks, _decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Ship feature",
        goal="Implement feature",
        tasks=[
            {
                "title": "Code change",
                "acceptance": "patched",
                "affected_paths": ["README.md"],
                "suggested_role": "coder",
            }
        ],
    )
    # Make plan executable without approval for this test.
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE development_plans SET status='READY', policy_decision='ALLOW', "
            "risk_level='low' WHERE id=?",
            (plan.id,),
        )
        conn.commit()

    orch = handle_platform_request(
        method="POST",
        path="/api/orchestrations",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"plan_id": plan.id}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert orch is not None and orch.status == 200, getattr(orch, "body", None)
    orch_id = json.loads(orch.body)["orchestration"]["id"]
    return settings, store, env, headers, orch_id


def test_validate_workflow_schema_rejects_bad_kind() -> None:
    with pytest.raises(ValueError, match="workflow_node_kind_invalid"):
        validate_workflow_schema(
            {
                "nodes": [{"id": "n1", "kind": "magic"}],
                "edges": [],
            }
        )


def test_workflow_from_orchestration_and_advance(tmp_path: Path) -> None:
    settings, store, env, headers, orch_id = _create_orchestration(tmp_path)

    created = handle_platform_request(
        method="POST",
        path="/api/workflows/from-orchestration",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"orchestration_run_id": orch_id}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert created is not None and created.status == 200, getattr(created, "body", None)
    body = json.loads(created.body)
    assert body["workflow"]["status"] == "CREATED"
    assert body["workflow"]["orchestration_run_id"] == orch_id
    kinds = [s["kind"] for s in body["steps"]]
    assert "agent" in kinds
    assert "quality" in kinds
    assert "delivery" in kinds
    assert "end" in kinds
    run_id = body["workflow"]["id"]

    started = handle_platform_request(
        method="POST",
        path=f"/api/workflows/{run_id}/start",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert started is not None and started.status == 200
    started_body = json.loads(started.body)
    assert started_body["workflow"]["status"] in {"RUNNING", "WAITING_APPROVAL"}
    assert any(s["status"] in {"RUNNING", "WAITING_APPROVAL"} for s in started_body["steps"])

    # Advance until SUCCEEDED (bounded).
    status = started_body["workflow"]["status"]
    for _ in range(20):
        if status == "SUCCEEDED":
            break
        if status == "WAITING_APPROVAL":
            resumed = handle_platform_request(
                method="POST",
                path=f"/api/workflows/{run_id}/resume",
                headers=headers,
                body=b"{}",
                settings=settings,
                store=store,
                env=env,
                repo_root=tmp_path,
            )
            assert resumed is not None and resumed.status == 200
            status = json.loads(resumed.body)["workflow"]["status"]
            continue
        advanced = handle_platform_request(
            method="POST",
            path=f"/api/workflows/{run_id}/advance",
            headers=headers,
            body=b"{}",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp_path,
        )
        assert advanced is not None and advanced.status == 200, getattr(
            advanced, "body", None
        )
        status = json.loads(advanced.body)["workflow"]["status"]

    assert status == "SUCCEEDED"

    listed = handle_platform_request(
        method="GET",
        path="/api/workflows",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert listed is not None and listed.status == 200
    assert any(w["id"] == run_id for w in json.loads(listed.body)["workflows"])
