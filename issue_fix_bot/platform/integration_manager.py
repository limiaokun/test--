"""P7 Integration Manager: collect / apply patches + draft Delivery records."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_APPLY_LOCKS: dict[str, threading.Lock] = {}
_APPLY_LOCKS_GUARD = threading.Lock()


def _apply_lock_for(run_id: str) -> threading.Lock:
    with _APPLY_LOCKS_GUARD:
        lock = _APPLY_LOCKS.get(run_id)
        if lock is None:
            lock = threading.Lock()
            _APPLY_LOCKS[run_id] = lock
        return lock

from issue_fix_bot.config import BotConfig
from issue_fix_bot.fleet import load_effective_bot_config
from issue_fix_bot.patch import (
    BUILTIN_FORBIDDEN_PATTERNS,
    PatchError,
    apply_patch,
    normalize_repo_path,
    PathPolicyError,
)
from issue_fix_bot.artifact_validate import validate_patch_artifact
from issue_fix_bot.platform.artifacts import read_artifact_bytes
from issue_fix_bot.platform.audit import record_audit
from issue_fix_bot.platform.delivery_policy import assert_patch_apply_allowed
from issue_fix_bot.platform.execution_policy import ExecutionPolicyDenied
from issue_fix_bot.platform.store import (
    DeliveryRecordRow,
    IntegrationPatchRow,
    IntegrationRunRow,
    PlatformStore,
)

APPLIED_FROM_ARTIFACT = "applied_from_artifact"
SKIPPED_NO_ARTIFACT = "skipped_no_artifact"
PATH_PLAN_PREVIEW = "path_plan_preview"


@dataclass(frozen=True)
class CollectResult:
    run: IntegrationRunRow
    patches: list[IntegrationPatchRow]
    created: int
    skipped: int


def _forbidden_hit(path: str) -> str | None:
    try:
        normalized = normalize_repo_path(path)
    except PathPolicyError as exc:
        return str(exc)
    for pattern in BUILTIN_FORBIDDEN_PATTERNS:
        # simple glob-ish: treat **/ and trailing ** as prefix/suffix/contains
        if pattern.endswith("/**"):
            prefix = pattern[:-3]
            if normalized == prefix or normalized.startswith(prefix + "/"):
                return pattern
        elif "*" in pattern:
            # only handle trailing .* style like .env.*
            if pattern.startswith(".env") and normalized.startswith(".env"):
                return pattern
        elif normalized == pattern or normalized.endswith("/" + pattern):
            return pattern
    return None


def create_integration_from_orchestration(
    store: PlatformStore,
    *,
    tenant_id: int,
    orchestration_run_id: str,
    repository: str | None = None,
    created_by: int | None = None,
) -> IntegrationRunRow:
    orch = store.get_orchestration_run(
        tenant_id=tenant_id, run_id=orchestration_run_id
    )
    if orch is None:
        raise ValueError("orchestration_not_found")
    repo = repository
    if not repo:
        executions = store.list_agent_executions(
            tenant_id, orchestration_run_id=orchestration_run_id, limit=20
        )
        for ex in executions:
            if ex.repository:
                repo = ex.repository
                break
    if not repo:
        for bound in store.list_repositories_for_project(
            tenant_id=tenant_id, project_id=orch.project_id
        ):
            if bound.enabled:
                repo = bound.full_name
                break
    return store.create_integration_run(
        tenant_id=tenant_id,
        project_id=orch.project_id,
        orchestration_run_id=orch.id,
        plan_id=orch.plan_id,
        repository=repo,
        created_by=created_by,
    )


def collect_patches_from_orchestration(
    store: PlatformStore,
    *,
    tenant_id: int,
    integration_run_id: str,
) -> CollectResult:
    run = store.get_integration_run(tenant_id=tenant_id, run_id=integration_run_id)
    if run is None:
        raise ValueError("integration_not_found")
    if not run.orchestration_run_id:
        raise ValueError("orchestration_required")

    existing = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=integration_run_id
    )
    seen_exec = {p.agent_execution_id for p in existing if p.agent_execution_id}

    assignments = {
        a.agent_instance_id: a
        for a in store.list_orchestration_assignments(
            tenant_id=tenant_id, run_id=run.orchestration_run_id
        )
        if a.agent_instance_id
    }
    executions = store.list_agent_executions(
        tenant_id, orchestration_run_id=run.orchestration_run_id, limit=200
    )

    created = 0
    skipped = 0
    patches: list[IntegrationPatchRow] = list(existing)
    for ex in reversed(executions):  # oldest first for patch order
        if ex.id in seen_exec:
            skipped += 1
            continue
        role = None
        asg = assignments.get(ex.agent_instance_id)
        if asg is not None:
            role = asg.role
        # Prefer fix-mode executions as patch candidates; others marked skipped.
        if (ex.mode or "").lower() not in {"fix", "ci_fix"}:
            patch = store.add_integration_patch(
                tenant_id=tenant_id,
                integration_run_id=run.id,
                agent_execution_id=ex.id,
                platform_task_id=ex.platform_task_id,
                role=role,
                patch_ref=None,
                status="SKIPPED",
                notes=f"mode={ex.mode} produces no code patch",
            )
            patches.append(patch)
            created += 1
            continue

        affected: list[str] = []
        # Pull affected paths from assignment plan task when available
        if asg is not None and asg.plan_task_id and run.plan_id:
            for task in store.list_plan_tasks(tenant_id=tenant_id, plan_id=run.plan_id):
                if task.id == asg.plan_task_id:
                    affected = list(task.affected_paths or [])
                    break

        conflicts: list[str] = []
        for path in affected:
            hit = _forbidden_hit(path)
            if hit:
                conflicts.append(path)

        status = "PENDING"
        notes = None
        if conflicts:
            status = "REJECTED"
            notes = "forbidden_path_policy"
        patch = store.add_integration_patch(
            tenant_id=tenant_id,
            integration_run_id=run.id,
            agent_execution_id=ex.id,
            platform_task_id=ex.platform_task_id,
            role=role,
            patch_ref=ex.platform_task_id,
            status=status,
            conflict_paths=conflicts,
            notes=notes,
        )
        patches.append(patch)
        created += 1

    # Cross-patch path conflicts among PENDING entries
    _mark_overlapping_pending(store, tenant_id=tenant_id, patches=patches)
    patches = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=integration_run_id
    )
    return CollectResult(run=run, patches=patches, created=created, skipped=skipped)


def validate_patch_paths(paths: list[str]) -> dict[str, Any]:
    ok: list[str] = []
    bad: list[dict[str, str]] = []
    for path in paths:
        hit = _forbidden_hit(path)
        if hit:
            bad.append({"path": path, "rule": hit})
        else:
            try:
                ok.append(normalize_repo_path(path))
            except PathPolicyError as exc:
                bad.append({"path": path, "rule": str(exc)})
    return {"ok": ok, "rejected": bad}


def _patch_paths_for_row(
    store: PlatformStore,
    *,
    tenant_id: int,
    run: IntegrationRunRow,
    patch: IntegrationPatchRow,
) -> list[str]:
    if patch.conflict_paths:
        # may already include forbidden; still use plan paths when available
        pass
    if not run.plan_id or not patch.agent_execution_id:
        return list(patch.conflict_paths or [])
    execution = store.get_agent_execution(
        tenant_id=tenant_id, execution_id=patch.agent_execution_id
    )
    if execution is None or not execution.agent_instance_id:
        return []
    asg = None
    if run.orchestration_run_id:
        asg = store.find_assignment_for_instance(
            tenant_id=tenant_id,
            run_id=run.orchestration_run_id,
            agent_instance_id=execution.agent_instance_id,
        )
    if asg is None or not asg.plan_task_id:
        return []
    for task in store.list_plan_tasks(tenant_id=tenant_id, plan_id=run.plan_id):
        if task.id == asg.plan_task_id:
            return list(task.affected_paths or [])
    return []


def _mark_overlapping_pending(
    store: PlatformStore,
    *,
    tenant_id: int,
    patches: list[IntegrationPatchRow],
) -> None:
    claimed: dict[str, str] = {}
    for patch in patches:
        if patch.status != "PENDING":
            continue
        run = store.get_integration_run(
            tenant_id=tenant_id, run_id=patch.integration_run_id
        )
        if run is None:
            continue
        paths = _patch_paths_for_row(
            store, tenant_id=tenant_id, run=run, patch=patch
        )
        overlaps = [p for p in paths if p in claimed]
        if overlaps:
            store.update_integration_patch_status(
                tenant_id=tenant_id,
                patch_id=patch.id,
                status="REJECTED",
                conflict_paths=overlaps,
                notes=f"path_conflict_with={claimed[overlaps[0]]}",
            )
            continue
        for path in paths:
            claimed[path] = patch.id


@dataclass(frozen=True)
class ApplyResult:
    run: IntegrationRunRow
    workspace: str
    applied: list[str]
    rejected: list[str]
    patches: list[IntegrationPatchRow]


def integration_workspace_root(repo_root: Path, run_id: str) -> Path:
    return (
        Path(repo_root).resolve()
        / ".issue-fix-bot"
        / "integrations"
        / run_id
        / "workspace"
    )


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def prepare_integration_workspace(
    repo_root: Path, run_id: str, *, reset: bool = True
) -> Path:
    workspace = integration_workspace_root(repo_root, run_id)
    if workspace.exists() and not reset:
        return workspace
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    _git(workspace, "init")
    _git(workspace, "config", "user.name", "issue-fix-bot")
    _git(workspace, "config", "user.email", "issue-fix-bot@users.noreply.github.com")
    (workspace / "README.integration").write_text(
        f"Integration workspace for {run_id}\n", encoding="utf-8"
    )
    _git(workspace, "add", "-A")
    _git(workspace, "commit", "-m", "integration base")
    return workspace


def _resolve_patch_file(
    store: PlatformStore,
    *,
    platform_task_id: str | None,
    repo_root: Path,
    workspace: Path,
    patch_id: str,
) -> Path | None:
    if not platform_task_id:
        return None
    artifact = store.get_task_artifact(task_id=platform_task_id, kind="patch")
    if artifact is None:
        return None
    raw = read_artifact_bytes(store, artifact, repo_root=repo_root)
    if not raw:
        return None
    out = workspace.parent / "patches" / f"{patch_id}.patch"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    return out


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_artifact_applied_patch(patch: IntegrationPatchRow) -> bool:
    if patch.status != "APPLIED":
        return False
    if patch.apply_mode == "artifact":
        return True
    return (patch.notes or "") == APPLIED_FROM_ARTIFACT


def _audit_apply_denied(
    store: PlatformStore,
    *,
    tenant_id: int,
    actor_user_id: int | None,
    integration_run_id: str,
    rejection_reason: str,
    patch_id: str | None = None,
    execution_id: str | None = None,
    attempt_id: str | None = None,
    attempt_generation: int | None = None,
    attempt_status: str | None = None,
) -> None:
    """Persist a single Artifact Gate deny audit (DEF-B31A-02)."""
    detail: dict[str, Any] = {
        "tenant_id": tenant_id,
        "actor_user_id": actor_user_id,
        "integration_run_id": integration_run_id,
        "rejection_reason": rejection_reason,
        "error_code": "artifact_gate_rejected",
    }
    if patch_id is not None:
        detail["patch_id"] = patch_id
    if execution_id is not None:
        detail["execution_id"] = execution_id
    if attempt_id is not None:
        detail["attempt_id"] = attempt_id
    if attempt_generation is not None:
        detail["attempt_generation"] = attempt_generation
    if attempt_status is not None:
        detail["attempt_status"] = attempt_status
    record_audit(
        store,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        action="integration.apply.denied",
        resource_type="integration",
        resource_id=integration_run_id,
        detail=detail,
    )


def _enforce_apply_gates(
    store: PlatformStore,
    *,
    tenant_id: int,
    run: IntegrationRunRow,
    actor_user_id: int | None,
) -> None:
    """Artifact Gate + B2 Policy before any Workspace write (OBS-B31A-03).

    No disable flag. Direct callers of the locked apply path cannot skip this.
    Gate rejection writes exactly one integration.apply.denied audit.
    """
    from issue_fix_bot.platform.b3.artifact_gate import assert_artifacts_deliverable
    from issue_fix_bot.platform.b3.permit import PermitError

    patches_pre = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=run.id
    )
    try:
        assert_artifacts_deliverable(store.db, patches_pre)
    except PermitError as exc:
        if exc.code == "artifact_gate_rejected":
            d = getattr(exc, "detail", {}) or {}
            _audit_apply_denied(
                store,
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                integration_run_id=run.id,
                rejection_reason=str(d.get("rejection_reason") or exc.message),
                patch_id=d.get("patch_id"),
                execution_id=d.get("execution_id"),
                attempt_id=d.get("attempt_id"),
                attempt_generation=d.get("attempt_generation"),
                attempt_status=d.get("attempt_status"),
            )
        raise ValueError(exc.code) from exc

    try:
        assert_patch_apply_allowed(
            store,
            tenant_id=tenant_id,
            plan_id=run.plan_id,
            repository=run.repository,
            actor_user_id=actor_user_id,
            integration_run_id=run.id,
            audit=True,
        )
    except ExecutionPolicyDenied as exc:
        raise ValueError(exc.verdict.error_code or "policy_denied") from exc


def apply_integration_patches(
    store: PlatformStore,
    *,
    tenant_id: int,
    integration_run_id: str,
    repo_root: Path,
    actor_user_id: int | None = None,
    preview: bool = False,
) -> ApplyResult:
    """Apply real patch artifacts into the integration workspace.

    B2: path_plan without artifact cannot reach APPLIED on the formal path.
    Set preview=True only for explicit debug; still never marks APPLIED.

    B3.1a: Artifact Gate + B2 Policy always run on the write path (no disable
    flag). Locked apply also enforces the same gates (OBS-B31A-03).
    """
    run = store.get_integration_run(tenant_id=tenant_id, run_id=integration_run_id)
    if run is None:
        raise ValueError("integration_not_found")
    if run.status not in {"CREATED", "RUNNING", "FAILED", "SUCCEEDED"}:
        raise ValueError("integration_not_applicable")

    with _apply_lock_for(run.id):
        # Re-read under lock for concurrent apply / idempotent re-entry.
        fresh = store.get_integration_run(tenant_id=tenant_id, run_id=run.id)
        assert fresh is not None
        return _apply_integration_patches_locked(
            store,
            tenant_id=tenant_id,
            run=fresh,
            repo_root=repo_root,
            actor_user_id=actor_user_id,
            preview=preview,
        )


def _apply_integration_patches_locked(
    store: PlatformStore,
    *,
    tenant_id: int,
    run: IntegrationRunRow,
    repo_root: Path,
    actor_user_id: int | None,
    preview: bool,
) -> ApplyResult:
    # Unconditional gates before prepare_integration_workspace / git apply.
    _enforce_apply_gates(
        store,
        tenant_id=tenant_id,
        run=run,
        actor_user_id=actor_user_id,
    )

    patches = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=run.id
    )
    already_applied = [
        p for p in patches if p.status == "APPLIED" and is_artifact_applied_patch(p)
    ]
    workspace = prepare_integration_workspace(
        repo_root, run.id, reset=not already_applied
    )
    if run.status == "SUCCEEDED" and already_applied and not any(
        p.status == "PENDING" for p in patches
    ):
        return ApplyResult(
            run=run,
            workspace=str(workspace),
            applied=[p.id for p in already_applied],
            rejected=[],
            patches=patches,
        )
    if run.status not in {"RUNNING", "SUCCEEDED"}:
        run = store.transition_integration_run(
            tenant_id=tenant_id, run_id=run.id, action="start"
        )
    elif run.status == "SUCCEEDED" and any(p.status == "PENDING" for p in patches):
        run = store.transition_integration_run(
            tenant_id=tenant_id, run_id=run.id, action="start"
        )

    bot_cfg = load_effective_bot_config(
        repo_root, repository=run.repository
    ).config
    if not isinstance(bot_cfg, BotConfig):
        bot_cfg = BotConfig()

    patches = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=run.id
    )
    claimed: dict[str, str] = {}
    applied: list[str] = []
    rejected: list[str] = []

    for patch in patches:
        if patch.status == "APPLIED" and is_artifact_applied_patch(patch):
            # Idempotent: already formally applied.
            for path in patch.file_changes or _patch_paths_for_row(
                store, tenant_id=tenant_id, run=run, patch=patch
            ):
                claimed[path] = patch.id
            applied.append(patch.id)
            continue
        if patch.status != "PENDING":
            continue

        paths = _patch_paths_for_row(
            store, tenant_id=tenant_id, run=run, patch=patch
        )
        overlaps = [p for p in paths if p in claimed]
        if overlaps:
            store.update_integration_patch_status(
                tenant_id=tenant_id,
                patch_id=patch.id,
                status="REJECTED",
                conflict_paths=overlaps,
                notes="apply_path_conflict",
                expected_status="PENDING",
            )
            rejected.append(patch.id)
            continue

        claimed_row = store.update_integration_patch_status(
            tenant_id=tenant_id,
            patch_id=patch.id,
            status="VALIDATING",
            notes="validating_artifact",
            validation_status="VALIDATING",
            expected_status="PENDING",
        )
        if claimed_row is None:
            # Concurrent claim lost.
            rejected.append(patch.id)
            continue

        patch_file = _resolve_patch_file(
            store,
            platform_task_id=patch.platform_task_id,
            repo_root=repo_root,
            workspace=workspace,
            patch_id=patch.id,
        )
        if patch_file is None:
            # Formal path: no real artifact ⇒ never APPLIED.
            # Optional preview materializes placeholders without APPLIED.
            if preview:
                for rel in paths:
                    try:
                        normalized = normalize_repo_path(rel)
                    except PathPolicyError:
                        continue
                    target = workspace / normalized
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if not target.exists():
                        target.write_text(
                            f"# preview path_plan by {patch.id}\n",
                            encoding="utf-8",
                        )
                marker = (
                    workspace / ".issue-fix-bot" / "preview" / f"{patch.id}.json"
                )
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(
                    json.dumps(
                        {
                            "patch_id": patch.id,
                            "paths": paths,
                            "mode": PATH_PLAN_PREVIEW,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                _git(workspace, "add", "-A")
                _git(workspace, "commit", "-m", f"preview path_plan {patch.id}")
            store.update_integration_patch_status(
                tenant_id=tenant_id,
                patch_id=patch.id,
                status="SKIPPED_NO_ARTIFACT",
                notes=SKIPPED_NO_ARTIFACT,
                apply_mode=PATH_PLAN_PREVIEW if preview else None,
                validation_status="INVALID",
            )
            rejected.append(patch.id)
            continue

        try:
            content_sha = _sha256_file(patch_file)
            report = validate_patch_artifact(
                workspace,
                patch_file,
                bot_cfg,
                base_commit=run.base_sha,
            )
            if not report.ok or not report.changed_files:
                store.update_integration_patch_status(
                    tenant_id=tenant_id,
                    patch_id=patch.id,
                    status="INVALID",
                    notes=f"validation_failed:{report.error or 'invalid_patch'}",
                    content_sha256=content_sha,
                    validation_status="INVALID",
                    apply_mode="artifact",
                    file_changes=list(report.changed_files or []),
                )
                rejected.append(patch.id)
                continue

            # Re-check authorization immediately before side effects.
            try:
                assert_patch_apply_allowed(
                    store,
                    tenant_id=tenant_id,
                    plan_id=run.plan_id,
                    repository=run.repository,
                    actor_user_id=actor_user_id,
                    integration_run_id=run.id,
                    patch_id=patch.id,
                    audit=True,
                )
            except ExecutionPolicyDenied as exc:
                store.update_integration_patch_status(
                    tenant_id=tenant_id,
                    patch_id=patch.id,
                    status="REJECTED",
                    notes=f"apply_denied:{exc.verdict.error_code or 'policy_denied'}",
                    content_sha256=content_sha,
                    validation_status="VALIDATED",
                    apply_mode="artifact",
                    file_changes=list(report.changed_files),
                )
                rejected.append(patch.id)
                continue

            # Verify immutable content stamp before apply.
            if content_sha != _sha256_file(patch_file):
                store.update_integration_patch_status(
                    tenant_id=tenant_id,
                    patch_id=patch.id,
                    status="INVALID",
                    notes="content_sha256_mismatch",
                    content_sha256=content_sha,
                    validation_status="INVALID",
                    apply_mode="artifact",
                )
                rejected.append(patch.id)
                continue

            apply_patch(workspace, patch_file)
            _git(workspace, "add", "-A")
            commit = _git(workspace, "commit", "-m", f"apply {patch.id}")
            if commit.returncode != 0 and "nothing to commit" not in (
                commit.stdout + commit.stderr
            ):
                raise PatchError(commit.stderr or "commit failed")
            head = _git(workspace, "rev-parse", "HEAD")
            head_sha = (head.stdout or "").strip() or None

            updated = store.update_integration_patch_status(
                tenant_id=tenant_id,
                patch_id=patch.id,
                status="APPLIED",
                conflict_paths=[],
                notes=APPLIED_FROM_ARTIFACT,
                apply_mode="artifact",
                content_sha256=content_sha,
                validation_status="VALIDATED",
                base_sha=run.base_sha or head_sha,
                file_changes=list(report.changed_files),
                expected_status="VALIDATING",
            )
            if updated is None:
                # Lost race after apply — roll back workspace commit.
                _git(workspace, "reset", "--hard", "HEAD~1")
                rejected.append(patch.id)
                continue
            for path in report.changed_files:
                claimed[path] = patch.id
            applied.append(patch.id)
        except (PatchError, OSError) as exc:
            _git(workspace, "reset", "--hard", "HEAD")
            _git(workspace, "clean", "-fd")
            store.update_integration_patch_status(
                tenant_id=tenant_id,
                patch_id=patch.id,
                status="APPLY_FAILED",
                notes=f"apply_failed:{exc}",
                validation_status="VALIDATED",
                apply_mode="artifact",
            )
            rejected.append(patch.id)

    summary = (
        f"applied={len(applied)} rejected={len(rejected)} "
        f"workspace={workspace}"
    )
    store.transition_integration_run(
        tenant_id=tenant_id,
        run_id=run.id,
        action="complete" if applied else "fail",
        result_summary=summary,
        error=None if applied else "all_patches_rejected_or_missing_artifact",
    )
    updated = store.get_integration_run(tenant_id=tenant_id, run_id=run.id)
    assert updated is not None
    return ApplyResult(
        run=updated,
        workspace=str(workspace),
        applied=applied,
        rejected=rejected,
        patches=store.list_integration_patches(
            tenant_id=tenant_id, integration_run_id=run.id
        ),
    )


def create_draft_delivery(
    store: PlatformStore,
    *,
    tenant_id: int,
    integration_run_id: str,
    created_by: int | None = None,
) -> DeliveryRecordRow:
    from issue_fix_bot.platform.delivery_policy import assert_draft_pr_publish_allowed

    run = store.get_integration_run(tenant_id=tenant_id, run_id=integration_run_id)
    if run is None:
        raise ValueError("integration_not_found")
    try:
        assert_draft_pr_publish_allowed(
            store,
            tenant_id=tenant_id,
            plan_id=run.plan_id,
            repository=run.repository,
            actor_user_id=created_by,
            integration_run_id=run.id,
            audit=True,
        )
    except ExecutionPolicyDenied as exc:
        raise ValueError(exc.verdict.error_code or "policy_denied") from exc

    patches = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=run.id
    )
    applied = [p for p in patches if is_artifact_applied_patch(p)]
    if not applied:
        raise ValueError("patch_artifact_required")
    # Idempotent: reuse existing DRAFT_READY for same integration.
    existing = store.list_delivery_records(
        tenant_id=tenant_id, integration_run_id=run.id, limit=20
    )
    for row in existing:
        if row.status in {"DRAFT_READY", "PUBLISHING", "PUBLISHED", "DRY_RUN_OK"}:
            if row.detail.get("applied_from_artifact") is True:
                return row
    branch = f"issue-fix-bot/integration-{run.id[-8:]}"
    detail = {
        "applied_patch_ids": [p.id for p in applied],
        "rejected_patch_ids": [
            p.id
            for p in patches
            if p.status
            in {"REJECTED", "INVALID", "SKIPPED_NO_ARTIFACT", "APPLY_FAILED"}
        ],
        "publisher": "issue_fix_bot.publisher",
        "ready_for_draft_pr": True,
        "applied_from_artifact": True,
        "apply_modes": [p.apply_mode or "artifact" for p in applied],
        "content_sha256": [p.content_sha256 for p in applied if p.content_sha256],
    }
    return store.create_delivery_record(
        tenant_id=tenant_id,
        integration_run_id=run.id,
        orchestration_run_id=run.orchestration_run_id,
        repository=run.repository,
        status="DRAFT_READY",
        delivery_kind="draft_pr",
        branch=branch,
        summary=(
            f"Draft delivery ready with {len(applied)} artifact-applied patch(es) "
            f"for {run.repository or 'repository'}"
        ),
        detail=detail,
        created_by=created_by,
    )
