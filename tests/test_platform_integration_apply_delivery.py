"""B2: Integration apply requires real patch artifact; delivery/publish gated."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.artifacts import artifacts_root
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from tests._b3_delivery_fixtures import bind_succeeded_patch_attempt

_MIN_PATCH = """diff --git a/hello.md b/hello.md
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/hello.md
@@ -0,0 +1 @@
+hello from artifact
"""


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


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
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


def _seed_patch_artifact(store: PlatformStore, *, tmp_path: Path, task_id: str) -> None:
    attempt = store.create_task_attempt(
        task_id=task_id, attempt_no=1, status="succeeded", finished=True
    )
    rel = f"{task_id}/changes.patch"
    root = artifacts_root(tmp_path)
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = _MIN_PATCH.encode("utf-8")
    target.write_bytes(raw)
    store.upsert_task_artifact(
        task_id=task_id,
        attempt_id=attempt.id,
        kind="patch",
        path=rel,
        content_type="text/x-diff; charset=utf-8",
        bytes_count=len(raw),
    )


def _bootstrap_integration(tmp_path: Path):
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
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
        created_by=user.id,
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
    return settings, store, env, headers, tenant, run_id, json.loads(collected.body)


def test_path_plan_without_artifact_cannot_apply(tmp_path: Path) -> None:
    settings, store, env, headers, tenant, run_id, collected = _bootstrap_integration(tmp_path)
    assert collected["created"] >= 1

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
    assert applied is not None and applied.status == 400
    body = json.loads(applied.body)
    assert body["error"] == "artifact_gate_rejected"
    assert body["applied"] is False
    patches = store.list_integration_patches(tenant_id=tenant.id, integration_run_id=run_id)
    assert all(p.status != "APPLIED" for p in patches)
    assert any(p.status == "PENDING" for p in patches)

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
    assert delivered is not None and delivered.status == 409
    assert json.loads(delivered.body)["error"] == "patch_artifact_required"


def test_apply_artifact_then_deliver_dry_run(tmp_path: Path) -> None:
    settings, store, env, headers, tenant, run_id, collected = _bootstrap_integration(tmp_path)
    patches = collected["patches"]
    pending = [p for p in patches if p.get("status") == "PENDING"]
    assert pending
    task_id = pending[0]["platform_task_id"]
    assert task_id
    assert pending[0]["agent_execution_id"]
    bind_succeeded_patch_attempt(
        store,
        tenant_id=tenant.id,
        patch_id=pending[0]["id"],
        execution_id=pending[0]["agent_execution_id"],
    )
    # Ensure task row exists for FK
    if store.get_task(tenant_id=tenant.id, task_id=task_id) is None:
        store.upsert_task(
            id=task_id,
            tenant_id=tenant.id,
            repository="alice/demo",
            issue_number=1,
            issue_title="t",
            mode="fix",
            status="succeeded",
            queue_job_id=task_id,
            delivery_id=None,
            attempts=1,
            max_attempts=3,
            last_error=None,
            reason="fixture",
        )
    _seed_patch_artifact(store, tmp_path=tmp_path, task_id=task_id)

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
    assert (workspace / "hello.md").is_file()
    row = store.list_integration_patches(tenant_id=tenant.id, integration_run_id=run_id)
    applied_rows = [p for p in row if p.status == "APPLIED"]
    assert applied_rows
    assert applied_rows[0].apply_mode == "artifact"
    assert applied_rows[0].content_sha256
    assert applied_rows[0].notes == "applied_from_artifact"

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
    assert delivery["detail"]["applied_from_artifact"] is True
    assert delivery["detail"]["ready_for_draft_pr"] is True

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
    assert pub_body["delivery"]["status"] == "DRY_RUN_OK"
    assert pub_body["pull_request_url"] in (None, "")
    assert "hello.md" in pub_body["changed_files"]
