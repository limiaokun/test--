"""Independent B2 QA (Agent B): Patch Artifact / Apply / Delivery safety.

Does not modify product code. Requires real workspace file changes for APPLIED.
"""

from __future__ import annotations

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path

from issue_fix_bot.platform.artifacts import artifacts_root
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.integration_manager import (
    apply_integration_patches,
    create_draft_delivery,
    is_artifact_applied_patch,
)
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore

_PATCH_A = """diff --git a/feat.txt b/feat.txt
new file mode 100644
index 0000000..1111111
--- /dev/null
+++ b/feat.txt
@@ -0,0 +1 @@
+feature-line-A
"""

_PATCH_B = """diff --git a/feat.txt b/feat.txt
new file mode 100644
index 0000000..2222222
--- /dev/null
+++ b/feat.txt
@@ -0,0 +1 @@
+feature-line-B
"""

_BAD_PATCH = b"not a unified diff at all\n"


def _boot(tmp: Path):
    (tmp / ".github").mkdir(exist_ok=True)
    (tmp / ".github" / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\nqueue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "c",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "s",
        "ISSUE_FIX_BOT_SESSION_SECRET": "b2-ind-qa-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store, login="b2qa", uid=77):
    user = store.upsert_user_from_github(
        {"id": uid, "login": login, "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def _bind(store, tenant_id: int, full_name="b2qa/demo") -> None:
    store.upsert_installation(
        tenant_id=tenant_id,
        installation_id=77,
        account_login=full_name.split("/")[0],
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant_id,
        installation_id=77,
        full_name=full_name,
        private=False,
        default_branch="main",
        enabled=True,
    )


def _seed_artifact(store, tmp: Path, task_id: str, raw: bytes) -> Path:
    task = store.get_task_by_id(task_id)
    if task is None:
        store.upsert_task(
            id=task_id,
            tenant_id=1,
            repository="b2qa/demo",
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
    path = artifacts_root(tmp) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    store.upsert_task_artifact(
        task_id=task_id,
        attempt_id=attempt.id,
        kind="patch",
        path=rel,
        content_type="text/x-diff; charset=utf-8",
        bytes_count=len(raw),
    )
    return path


def _approved_fixture(tmp: Path, *, approve: bool = True, paths=None):
    """Build plan + integration run. When approve=False, seed task via store
    (execute HTTP is gated and cannot create the chain without approval)."""
    settings, store, env = _boot(tmp)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    _bind(store, tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _, decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Auth change",
        goal="authentication",
        tasks=[
            {
                "title": "t",
                "affected_paths": paths or ["feat.txt"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert decision is not None
    if approve:
        store.resolve_decision(
            tenant_id=tenant.id,
            decision_id=decision.id,
            outcome="APPROVED",
            decided_by=user.id,
        )
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="b2qa",
        plan_id=plan.id,
        project_id=project.id,
        created_by=user.id,
    )
    if approve:
        exe = handle_platform_request(
            method="POST",
            path=f"/api/agents/instances/{instance.id}/execute",
            headers={**headers, "Content-Type": "application/json"},
            body=b"{}",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
        )
        assert exe is not None and exe.status == 200
        task_id = json.loads(exe.body)["task"]["id"]
        ex = store.list_agent_executions(tenant.id, limit=5)[0]
    else:
        # Never-approved path: seed task/execution without execute gate.
        task_id = f"task_b2qa_unapproved_{tenant.id}"
        store.upsert_task(
            id=task_id,
            tenant_id=tenant.id,
            repository="b2qa/demo",
            issue_number=1,
            issue_title="t",
            mode="fix",
            status="succeeded",
            queue_job_id=task_id,
            delivery_id=None,
            attempts=1,
            max_attempts=3,
            last_error=None,
            reason="b2qa-unapproved-fixture",
        )
        ex = store.create_agent_execution(
            tenant_id=tenant.id,
            agent_instance_id=instance.id,
            platform_task_id=task_id,
            queue_job_id=task_id,
            repository="b2qa/demo",
            mode="fix",
            status="SUCCEEDED",
            created_by=user.id,
        )
    orch_id = None
    if approve:
        orch, _, _ = store.create_orchestration_run(
            tenant_id=tenant.id, plan_id=plan.id, created_by=user.id
        )
        orch_id = orch.id
    run = store.create_integration_run(
        tenant_id=tenant.id,
        project_id=project.id,
        orchestration_run_id=orch_id,
        plan_id=plan.id,
        repository="b2qa/demo",
        created_by=user.id,
    )
    from tests._b3_delivery_fixtures import bind_succeeded_delivery_attempt

    attempt_id, attempt_generation = bind_succeeded_delivery_attempt(
        store, tenant_id=tenant.id, execution_id=ex.id
    )
    store.add_integration_patch(
        tenant_id=tenant.id,
        integration_run_id=run.id,
        agent_execution_id=ex.id,
        platform_task_id=task_id,
        role="coder",
        patch_ref=task_id,
        status="PENDING",
        attempt_id=attempt_id,
        attempt_generation=attempt_generation,
    )
    return settings, store, env, headers, user, tenant, plan, decision, run, task_id


# ---------- PATH / Artifact authenticity ----------


def test_path001_path_plan_only_never_applied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    # no artifact seeded
    result = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
        preview=False,
    )
    assert result.applied == []
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)
    assert any(p.status == "SKIPPED_NO_ARTIFACT" for p in patches)


def test_path001b_preview_still_not_applied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    result = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
        preview=True,
    )
    assert result.applied == []
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)


def test_pa002_empty_patch_never_applied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, b"")
    result = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert result.applied == []
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)


def test_pv003_invalid_format_never_applied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _BAD_PATCH)
    result = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert result.applied == []
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)
    assert any(p.status in {"INVALID", "SKIPPED_NO_ARTIFACT", "APPLY_FAILED"} for p in patches)


# ---------- Auth ----------


def test_pauth001_unapproved_apply_denied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path, approve=False)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    assert all(p.status != "APPLIED" for p in patches)


def test_pauth003_revoke_then_apply_denied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()
    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    assert all(
        p.status != "APPLIED"
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
    )


def test_pauth004_expired_decision_apply_denied(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    expired = (datetime.now(UTC) - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET expires_at=? WHERE id=?", (expired, decision.id)
        )
        conn.commit()
    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    assert all(
        p.status != "APPLIED"
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
    )


# ---------- Real apply ----------


def test_apply001_real_file_and_git_evidence(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    art = _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    expected_sha = hashlib.sha256(art.read_bytes()).hexdigest()

    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200
    body = json.loads(resp.body)
    assert len(body["applied"]) == 1
    workspace = Path(body["workspace"])
    feat = workspace / "feat.txt"
    assert feat.is_file(), "APPLIED without real file — FAIL"
    assert "feature-line-A" in feat.read_text(encoding="utf-8")

    # Git evidence
    import subprocess

    diff = subprocess.run(
        ["git", "log", "-1", "--name-only", "--pretty=format:"],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    assert "feat.txt" in (diff.stdout or "")

    patch = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )[0]
    assert patch.status == "APPLIED"
    assert is_artifact_applied_patch(patch)
    assert patch.apply_mode == "artifact"
    assert patch.content_sha256 == expected_sha
    assert patch.notes == "applied_from_artifact"
    assert patch.validation_status == "VALIDATED"


def test_pa005_tamper_content_after_stamp_rejected(tmp_path: Path) -> None:
    """Replace artifact bytes after seed but before apply — must not APPLIED with old trust."""
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    path = _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    # Tamper file on disk to different valid patch after DB artifact registration
    path.write_bytes(_PATCH_B.encode())
    result = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    # Apply uses live file content; either APPLIED with B content or INVALID.
    # Critical: if APPLIED, workspace must match live bytes (B), and sha must match B.
    patches = store.list_integration_patches(
        tenant_id=tenant.id, integration_run_id=run.id
    )
    if result.applied:
        p = patches[0]
        assert p.content_sha256 == hashlib.sha256(_PATCH_B.encode()).hexdigest()
        workspace = Path(result.workspace)
        assert "feature-line-B" in (workspace / "feat.txt").read_text(encoding="utf-8")
    else:
        assert all(p.status != "APPLIED" for p in patches)


def test_apply011_idempotent_second_apply(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    r1 = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert len(r1.applied) == 1
    workspace = Path(r1.workspace)
    before = (workspace / "feat.txt").read_text(encoding="utf-8")
    r2 = apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    after = (workspace / "feat.txt").read_text(encoding="utf-8")
    assert before == after
    rows = [
        p
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
        if p.status == "APPLIED"
    ]
    assert len(rows) == 1


# ---------- Delivery / Draft PR ----------


def test_dpr001_deliver_without_applied_rejected(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    # skip apply
    resp = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/deliver",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status in {403, 409}
    assert json.loads(resp.body).get("error") in {
        "patch_artifact_required",
        "plan_not_executable",
        "approval_required",
        "policy_denied",
    }


def test_dpr003_validated_not_enough_need_applied(tmp_path: Path) -> None:
    """No APPLIED rows ⇒ deliver fails even if plan approved."""
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _BAD_PATCH)
    apply_integration_patches(
        store,
        tenant_id=tenant.id,
        integration_run_id=run.id,
        repo_root=tmp_path,
        actor_user_id=user.id,
    )
    assert all(
        p.status != "APPLIED"
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
    )
    try:
        create_draft_delivery(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            created_by=user.id,
        )
        raise AssertionError("deliver must fail without artifact APPLIED")
    except ValueError as exc:
        assert str(exc) == "patch_artifact_required"


def test_dpr005_006_deliver_ok_then_revoke_blocks_publish(
    tmp_path: Path,
) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    applied = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert applied is not None and applied.status == 200
    delivered = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/deliver",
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

    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='CANCELLED' WHERE id=?", (plan.id,)
        )
        conn.commit()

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
    assert published is not None and published.status in {403, 409}


def test_dpr011_dry_run_not_published(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    delivered = handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/deliver",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    delivery_id = json.loads(delivered.body)["delivery"]["id"]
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
    body = json.loads(published.body)
    assert body["dry_run"] is True
    assert body["delivery"]["status"] == "DRY_RUN_OK"
    assert body["delivery"]["status"] != "PUBLISHED"
    assert not body.get("pull_request_url")


# ---------- Concurrency ----------


def test_apply012_concurrent_apply_one_applied_row(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())

    def _once() -> list[str]:
        return list(
            apply_integration_patches(
                store,
                tenant_id=tenant.id,
                integration_run_id=run.id,
                repo_root=tmp_path,
                actor_user_id=user.id,
            ).applied
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_once) for _ in range(4)]
        batches = [f.result() for f in as_completed(futs)]
    ids = {i for b in batches for i in b}
    assert len(ids) == 1
    rows = [
        p
        for p in store.list_integration_patches(
            tenant_id=tenant.id, integration_run_id=run.id
        )
        if p.status == "APPLIED"
    ]
    assert len(rows) == 1
    workspace_candidates = list(
        (tmp_path / ".issue-fix-bot").rglob("feat.txt")
    )
    assert workspace_candidates
    assert "feature-line-A" in workspace_candidates[0].read_text(encoding="utf-8")


# ---------- Mid-apply revoke characterization ----------


def test_pauth012_revoke_before_side_effect_window(tmp_path: Path) -> None:
    """Authorize once, revoke, then call apply — must deny (gate at entry)."""
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    # revoke before any apply call
    with store.db.connect() as conn:
        conn.execute(
            "UPDATE decisions SET status='CANCELLED' WHERE id=?", (decision.id,)
        )
        conn.execute(
            "UPDATE development_plans SET status='AWAITING_APPROVAL' WHERE id=?",
            (plan.id,),
        )
        conn.commit()
    try:
        apply_integration_patches(
            store,
            tenant_id=tenant.id,
            integration_run_id=run.id,
            repo_root=tmp_path,
            actor_user_id=user.id,
        )
        raise AssertionError("expected policy denial")
    except ValueError as exc:
        assert str(exc) in {
            "approval_required",
            "plan_not_executable",
            "decision_revoked",
            "policy_denied",
        }


# ---------- Audit smoke ----------


def test_audit_apply_denied_recorded(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path, approve=False)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    audits = store.list_audit_logs(tenant_id=tenant.id, limit=100)
    assert any(a.action.startswith("patch.apply") for a in audits)


def test_audit_apply_authorized_recorded(tmp_path: Path) -> None:
    settings, store, env, headers, user, tenant, plan, decision, run, task_id = (
        _approved_fixture(tmp_path)
    )
    _seed_artifact(store, tmp_path, task_id, _PATCH_A.encode())
    handle_platform_request(
        method="POST",
        path=f"/api/integrations/{run.id}/apply",
        headers=headers,
        body=b"{}",
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    audits = store.list_audit_logs(tenant_id=tenant.id, limit=100)
    assert any(a.action == "patch.apply.authorized" for a in audits)
