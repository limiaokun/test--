"""P7b: Integration apply workspace + draft Delivery records."""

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


def test_apply_and_deliver(tmp_path: Path) -> None:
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
    assert orch is not None and orch.status == 200
    orch_id = json.loads(orch.body)["orchestration"]["id"]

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
    run_id = json.loads(created.body)["integration"]["id"]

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
    assert json.loads(collected.body)["created"] >= 1

    applied = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert applied is not None and applied.status == 200
    body = json.loads(applied.body)
    assert len(body["applied"]) >= 1
    assert body["integration"]["status"] == "SUCCEEDED"
    workspace = Path(body["workspace"])
    assert workspace.is_dir()

    delivered = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/deliver",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert delivered is not None and delivered.status == 200
    delivery = json.loads(delivered.body)["delivery"]
    assert delivery["status"] == "DRAFT_READY"
    assert delivery["delivery_kind"] == "draft_pr"
    assert delivery["branch"]
    assert delivery["detail"]["ready_for_draft_pr"] is True

    listed = handle_platform_request(
        method="GET",
        path="/api/deliveries",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert listed is not None and listed.status == 200
    assert any(d["id"] == delivery["id"] for d in json.loads(listed.body)["deliveries"])

    published = handle_platform_request(
        method="POST",
        path=f"/api/deliveries/{delivery['id']}/publish",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"dry_run": True}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert published is not None and published.status == 200
    pub_body = json.loads(published.body)
    assert pub_body["ok"] is True
    assert pub_body["dry_run"] is True
    assert pub_body["delivery"]["status"] == "PUBLISHED"
    assert pub_body["pull_request_url"]
    assert "README.md" in pub_body["changed_files"]
