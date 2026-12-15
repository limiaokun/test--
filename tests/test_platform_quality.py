"""P7.5 QLT: integration quality gate before publish."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from issue_fix_bot.platform.artifacts import artifacts_root
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from tests._b3_delivery_fixtures import bind_succeeded_patch_attempt

_MIN_PATCH = """diff --git a/README.md b/README.md
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/README.md
@@ -0,0 +1 @@
+# Integration workspace
"""


def _write_fleet(tmp_path: Path, *, test_command: str | None = None) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    fleet = "require_allowlist: false\nqueue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n"
    (github / "issue-fix-bot.fleet.yml").write_text(fleet, encoding="utf-8")
    yml = 'allowed_paths:\n  - "**"\n'
    if test_command:
        yml += f"test_command: {json.dumps(test_command)}\n"
    (github / "issue-fix-bot.yml").write_text(yml, encoding="utf-8")


def _settings(tmp_path: Path, *, test_command: str | None = None):
    _write_fleet(tmp_path, test_command=test_command)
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
    if store.get_task(tenant_id=1, task_id=task_id) is None:
        store.upsert_task(
            id=task_id,
            tenant_id=1,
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


def _prepare_applied_integration(tmp_path: Path, *, test_command: str | None):
    settings, store, env = _settings(tmp_path, test_command=test_command)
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
    for patch in json.loads(collected.body)["patches"]:
        if patch["status"] == "PENDING" and patch.get("agent_execution_id"):
            task_id = patch.get("platform_task_id")
            if task_id:
                _seed_patch_artifact(store, tmp_path=tmp_path, task_id=task_id)
            bind_succeeded_patch_attempt(
                store,
                tenant_id=tenant.id,
                patch_id=patch["id"],
                execution_id=patch["agent_execution_id"],
            )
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
    assert applied is not None and applied.status == 200, applied.body if applied else None
    return settings, store, env, headers, run_id


def test_quality_skipped_without_test_command(tmp_path: Path) -> None:
    settings, store, env, headers, run_id = _prepare_applied_integration(
        tmp_path, test_command=None
    )
    quality = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/quality",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert quality is not None and quality.status == 200
    body = json.loads(quality.body)
    assert body["skipped"] is True
    assert body["quality"]["status"] == "SKIPPED"

    detail = handle_platform_request(
        method="GET",
        path=f"/api/integrations/{run_id}",
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert detail is not None and detail.status == 200
    assert len(json.loads(detail.body)["qualities"]) >= 1


def test_quality_runs_command_and_gates_publish(tmp_path: Path) -> None:
    # Marker command so ensure_quality_for_publish knows a test_command exists.
    settings, store, env, headers, run_id = _prepare_applied_integration(
        tmp_path, test_command="true"
    )
    # Real executable check via override (avoids shell quoting / PATH issues).
    py = sys.executable.replace("\\", "/")
    run_cmd = f'{py} -c "import pathlib; assert pathlib.Path(\\"README.md\\").exists()"'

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
    delivery_id = json.loads(delivered.body)["delivery"]["id"]

    blocked = handle_platform_request(
        method="POST",
        path=f"/api/deliveries/{delivery_id}/publish",
        headers={**headers, "Content-Type": "application/json"},
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert blocked is not None and blocked.status == 409
    assert json.loads(blocked.body)["error"] == "quality_required"

    quality = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/quality",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"command": run_cmd}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert quality is not None and quality.status == 200
    qbody = json.loads(quality.body)
    assert qbody["quality"]["status"] == "PASSED", qbody["quality"].get("output")
    assert qbody["skipped"] is False

    published = handle_platform_request(
        method="POST",
        path=f"/api/deliveries/{delivery_id}/publish",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"dry_run": True}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert published is not None and published.status == 200
    assert json.loads(published.body)["delivery"]["status"] == "DRY_RUN_OK"


def test_quality_failure(tmp_path: Path) -> None:
    settings, store, env, headers, run_id = _prepare_applied_integration(
        tmp_path, test_command="true"
    )
    py = sys.executable.replace("\\", "/")
    fail_cmd = f'{py} -c "raise SystemExit(1)"'
    quality = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run_id}/quality",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"command": fail_cmd}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert quality is not None and quality.status == 200
    assert json.loads(quality.body)["quality"]["status"] == "FAILED"
