"""P7 Integration Manager: collect / apply patches + draft Delivery records."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from issue_fix_bot.patch import (
    BUILTIN_FORBIDDEN_PATTERNS,
    PatchError,
    apply_patch,
    normalize_repo_path,
    PathPolicyError,
)
from issue_fix_bot.platform.artifacts import read_artifact_bytes
from issue_fix_bot.platform.store import (
    DeliveryRecordRow,
    IntegrationPatchRow,
    IntegrationRunRow,
    PlatformStore,
)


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


def prepare_integration_workspace(repo_root: Path, run_id: str) -> Path:
    workspace = integration_workspace_root(repo_root, run_id)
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


def apply_integration_patches(
    store: PlatformStore,
    *,
    tenant_id: int,
    integration_run_id: str,
    repo_root: Path,
) -> ApplyResult:
    run = store.get_integration_run(tenant_id=tenant_id, run_id=integration_run_id)
    if run is None:
        raise ValueError("integration_not_found")
    if run.status not in {"CREATED", "RUNNING", "FAILED"}:
        raise ValueError("integration_not_applicable")

    workspace = prepare_integration_workspace(repo_root, run.id)
    # Ensure RUNNING while applying
    if run.status != "RUNNING":
        run = store.transition_integration_run(
            tenant_id=tenant_id, run_id=run.id, action="start"
        )

    patches = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=run.id
    )
    claimed: dict[str, str] = {}
    applied: list[str] = []
    rejected: list[str] = []

    for patch in patches:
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
            )
            rejected.append(patch.id)
            continue

        patch_file = _resolve_patch_file(
            store,
            platform_task_id=patch.platform_task_id,
            repo_root=repo_root,
            workspace=workspace,
            patch_id=patch.id,
        )
        try:
            if patch_file is not None:
                apply_patch(workspace, patch_file)
                _git(workspace, "add", "-A")
                commit = _git(workspace, "commit", "-m", f"apply {patch.id}")
                if commit.returncode != 0 and "nothing to commit" not in (
                    commit.stdout + commit.stderr
                ):
                    raise PatchError(commit.stderr or "commit failed")
                note = "applied_from_artifact"
            else:
                # Path-plan apply: materialize affected paths then commit
                for rel in paths:
                    try:
                        normalized = normalize_repo_path(rel)
                    except PathPolicyError:
                        continue
                    target = workspace / normalized
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if not target.exists():
                        target.write_text(
                            f"# integrated by {patch.id}\n", encoding="utf-8"
                        )
                marker = workspace / ".issue-fix-bot" / "applied" / f"{patch.id}.json"
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(
                    json.dumps(
                        {
                            "patch_id": patch.id,
                            "paths": paths,
                            "mode": "path_plan_validated",
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                _git(workspace, "add", "-A")
                _git(workspace, "commit", "-m", f"plan-apply {patch.id}")
                note = "path_plan_validated_no_artifact"
            store.update_integration_patch_status(
                tenant_id=tenant_id,
                patch_id=patch.id,
                status="APPLIED",
                conflict_paths=[],
                notes=note,
            )
            for path in paths:
                claimed[path] = patch.id
            applied.append(patch.id)
        except (PatchError, OSError) as exc:
            # rollback last worktree changes
            _git(workspace, "reset", "--hard", "HEAD")
            _git(workspace, "clean", "-fd")
            store.update_integration_patch_status(
                tenant_id=tenant_id,
                patch_id=patch.id,
                status="REJECTED",
                notes=f"apply_failed:{exc}",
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
        error=None if applied else "all_patches_rejected",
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
    run = store.get_integration_run(tenant_id=tenant_id, run_id=integration_run_id)
    if run is None:
        raise ValueError("integration_not_found")
    patches = store.list_integration_patches(
        tenant_id=tenant_id, integration_run_id=run.id
    )
    applied = [p for p in patches if p.status == "APPLIED"]
    if not applied:
        raise ValueError("no_applied_patches")
    branch = f"issue-fix-bot/integration-{run.id[-8:]}"
    detail = {
        "applied_patch_ids": [p.id for p in applied],
        "rejected_patch_ids": [p.id for p in patches if p.status == "REJECTED"],
        "publisher": "issue_fix_bot.publisher",
        "ready_for_draft_pr": True,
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
            f"Draft delivery ready with {len(applied)} applied patch(es) "
            f"for {run.repository or 'repository'}"
        ),
        detail=detail,
        created_by=created_by,
    )
