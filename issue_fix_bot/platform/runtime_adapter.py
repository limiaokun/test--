"""Runtime Adapter: bridge Agent Instance → queue / platform tasks (EXE-020).

Default adapter reuses the existing issue_fix_bot.cli pipeline via JobQueue
enqueue (same path as task.retry), recording an agent_executions row.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.provider_config import apply_provider_to_payload_for_repo
from issue_fix_bot.platform.store import (
    AgentExecutionRow,
    AgentInstanceRow,
    OrchestrationAssignmentRow,
    PlatformStore,
    SandboxInstanceRow,
    TaskRow,
)
from issue_fix_bot.platform.tasks import stamp_platform_task_id, upsert_task_from_queue_job
from issue_fix_bot.queue import create_job_queue, load_queue_settings

ADAPTER_CLI = "issue_fix_bot.cli"

# Agent Registry role → existing bot mode (fix / explain / review)
_ROLE_TO_MODE: dict[str, str] = {
    "coder": "fix",
    "reviewer": "review",
    "explainer": "explain",
    "planner": "explain",
    "tester": "fix",
}

_EXECUTABLE_INSTANCE_STATUSES = frozenset(
    {"CREATED", "READY", "FAILED", "QUEUED", "SUCCEEDED"}
)
_BLOCKED_INSTANCE_STATUSES = frozenset({"RUNNING", "CANCELLED"})


@dataclass(frozen=True)
class ExecuteResult:
    execution: AgentExecutionRow
    task: TaskRow | None
    instance: AgentInstanceRow
    assignment: OrchestrationAssignmentRow | None
    queue_job_id: str
    mode: str
    repository: str
    sandbox: SandboxInstanceRow | None = None


def mode_for_role(role: str | None) -> str:
    if not role:
        return "fix"
    key = role.strip().lower()
    return _ROLE_TO_MODE.get(key, "fix")


def resolve_repository_for_instance(
    store: PlatformStore,
    *,
    tenant_id: int,
    instance: AgentInstanceRow,
    repository: str | None = None,
) -> str:
    if repository and repository.strip():
        return repository.strip()

    if instance.plan_id:
        plan = store.get_development_plan(tenant_id=tenant_id, plan_id=instance.plan_id)
        if plan is not None and plan.requirement_id:
            req = store.get_requirement(
                tenant_id=tenant_id, requirement_id=plan.requirement_id
            )
            if req is not None and req.repository:
                return req.repository

    project_id = instance.project_id
    if project_id is None and instance.plan_id:
        plan = store.get_development_plan(tenant_id=tenant_id, plan_id=instance.plan_id)
        if plan is not None:
            project_id = plan.project_id

    if project_id is not None:
        for repo in store.list_repositories_for_project(
            tenant_id=tenant_id, project_id=project_id
        ):
            if repo.enabled:
                return repo.full_name
        for repo in store.list_repositories_for_project(
            tenant_id=tenant_id, project_id=project_id
        ):
            return repo.full_name

    for repo in store.list_repositories(tenant_id):
        if repo.enabled:
            return repo.full_name
    repos = store.list_repositories(tenant_id)
    if repos:
        return repos[0].full_name
    raise ValueError("repository_required")


def _plan_task_blob(
    store: PlatformStore, *, tenant_id: int, instance: AgentInstanceRow
) -> dict[str, Any]:
    title = instance.name
    body_parts: list[str] = []
    acceptance = None
    affected: list[str] = []
    if instance.plan_id and instance.plan_task_id:
        for task in store.list_plan_tasks(tenant_id=tenant_id, plan_id=instance.plan_id):
            if task.id == instance.plan_task_id:
                title = task.title or title
                if task.description:
                    body_parts.append(task.description)
                acceptance = task.acceptance
                affected = list(task.affected_paths or [])
                break
    elif instance.plan_id:
        plan = store.get_development_plan(tenant_id=tenant_id, plan_id=instance.plan_id)
        if plan is not None:
            title = plan.title or title
            if plan.goal:
                body_parts.append(plan.goal)
            if plan.scope:
                body_parts.append(plan.scope)
    return {
        "title": title,
        "body": "\n\n".join(body_parts).strip() or title,
        "acceptance": acceptance,
        "affected_paths": affected,
    }


def build_client_payload(
    *,
    store: PlatformStore,
    tenant_id: int,
    instance: AgentInstanceRow,
    repository: str,
    mode: str,
    role: str | None,
    orchestration_run_id: str | None,
    assignment_id: str | None,
    issue_number: int | None,
    prompt: str | None,
    model: str | None,
) -> dict[str, Any]:
    blob = _plan_task_blob(store, tenant_id=tenant_id, instance=instance)
    title = blob["title"]
    body = blob["body"]
    if blob.get("acceptance"):
        body = f"{body}\n\nAcceptance:\n{blob['acceptance']}".strip()
    if prompt:
        body = f"{body}\n\nAgent prompt:\n{prompt}".strip()

    number = int(issue_number) if issue_number is not None else 0
    comment_body = f"/bot {mode}\n\n{title}\n\n{body}".strip()
    issue: dict[str, Any] = {
        "number": number,
        "title": title,
        "body": body,
    }
    if mode == "review":
        # prepare/review expects a PR-shaped issue comment payload
        issue["pull_request"] = {"url": f"https://github.com/{repository}/pull/{number or 1}"}

    payload: dict[str, Any] = {
        "action": "created",
        "mode": mode,
        "source": "platform_runtime_adapter",
        "adapter": ADAPTER_CLI,
        "tenant_id": tenant_id,
        "agent_instance_id": instance.id,
        "template_id": instance.template_id,
        "template_version_id": instance.template_version_id,
        "plan_id": instance.plan_id,
        "plan_task_id": instance.plan_task_id,
        "orchestration_run_id": orchestration_run_id,
        "assignment_id": assignment_id,
        "role": role,
        "affected_paths": blob.get("affected_paths") or [],
        "repository": {"full_name": repository},
        "issue": issue,
        "comment": {
            "id": 0,
            "body": comment_body,
            "user": {"login": "platform", "type": "User"},
        },
    }
    if model:
        payload["model"] = model
    if prompt:
        payload["prompt_override"] = prompt
    return payload


def _stamp_collect_only(payload: dict[str, Any], collect_only: bool) -> dict[str, Any]:
    if collect_only:
        payload = {**payload, "collect_only": True}
    return payload


def execute_agent_instance(
    store: PlatformStore,
    *,
    tenant_id: int,
    instance_id: str,
    repo_root: Path,
    repository: str | None = None,
    mode: str | None = None,
    assignment_id: str | None = None,
    orchestration_run_id: str | None = None,
    issue_number: int | None = None,
    created_by: int | None = None,
    env: dict[str, str] | None = None,
    collect_only: bool = False,
) -> ExecuteResult:
    instance = store.get_agent_instance(tenant_id=tenant_id, instance_id=instance_id)
    if instance is None:
        raise ValueError("instance_not_found")
    if instance.status in _BLOCKED_INSTANCE_STATUSES:
        raise ValueError("instance_not_executable")

    # COST-004/005: hard stop when daily budget is exhausted.
    from issue_fix_bot.platform.cost_manager import enforce_budget

    enforce_budget(store, tenant_id=tenant_id)
    if instance.status not in _EXECUTABLE_INSTANCE_STATUSES and instance.status not in {
        "CREATED",
        "READY",
        "FAILED",
        "QUEUED",
        "SUCCEEDED",
    }:
        # Allow unknown future statuses only if not RUNNING/CANCELLED
        pass

    template = store.get_agent_template(
        tenant_id=tenant_id, template_id=instance.template_id
    )
    role = template.role if template is not None else None
    version = store.get_agent_template_version(
        tenant_id=tenant_id, version_id=instance.template_version_id
    )
    prompt = instance.prompt_override or (version.prompt if version else None)
    model = instance.model_override or (version.model if version else None)

    assignment: OrchestrationAssignmentRow | None = None
    if assignment_id:
        assignment = store.get_orchestration_assignment(
            tenant_id=tenant_id, assignment_id=assignment_id
        )
        if assignment is None or assignment.agent_instance_id != instance.id:
            raise ValueError("assignment_not_found")
        if not orchestration_run_id:
            orchestration_run_id = assignment.run_id
        if not role:
            role = assignment.role
    elif orchestration_run_id:
        assignment = store.find_assignment_for_instance(
            tenant_id=tenant_id,
            run_id=orchestration_run_id,
            agent_instance_id=instance.id,
        )
        if assignment is not None and not role:
            role = assignment.role
    else:
        assignment = store.find_latest_assignment_for_instance(
            tenant_id=tenant_id, agent_instance_id=instance.id
        )
        if assignment is not None:
            orchestration_run_id = assignment.run_id
            if not role:
                role = assignment.role

    resolved_mode = (mode or mode_for_role(role)).strip().lower()
    if resolved_mode not in {"fix", "explain", "review", "ci_fix"}:
        raise ValueError("invalid_mode")

    resolved_repo = resolve_repository_for_instance(
        store, tenant_id=tenant_id, instance=instance, repository=repository
    )

    from issue_fix_bot.platform.execution_policy import (
        ExecutionPolicyDenied,
        assert_execution_allowed,
    )

    gate_source = "orchestration" if (assignment_id or orchestration_run_id) else "runtime"
    try:
        assert_execution_allowed(
            store,
            tenant_id=tenant_id,
            instance_id=instance.id,
            orchestration_run_id=orchestration_run_id,
            assignment_id=assignment.id if assignment else assignment_id,
            source=gate_source,  # type: ignore[arg-type]
            actor_user_id=created_by,
            requested_mode=resolved_mode,
            requested_repository=resolved_repo,
            audit=True,
        )
    except ExecutionPolicyDenied as exc:
        raise ValueError(exc.verdict.error_code or "policy_denied") from exc

    payload = build_client_payload(
        store=store,
        tenant_id=tenant_id,
        instance=instance,
        repository=resolved_repo,
        mode=resolved_mode,
        role=role,
        orchestration_run_id=orchestration_run_id,
        assignment_id=assignment.id if assignment else None,
        issue_number=issue_number,
        prompt=prompt,
        model=model,
    )
    payload = _stamp_collect_only(payload, collect_only)
    payload = apply_provider_to_payload_for_repo(
        repo_root=repo_root,
        repository=resolved_repo,
        payload=payload,
        env=env,
        store=store,
    )

    settings_q = load_queue_settings(repo_root=repo_root)
    queue = create_job_queue(settings_q)
    job = queue.enqueue(
        repository=resolved_repo,
        client_payload=payload,
        delivery_id=None,
        reason=f"dispatch {resolved_mode} (agent {instance.id})",
    )
    stamped = stamp_platform_task_id(job)
    queue.save(stamped)
    task = upsert_task_from_queue_job(store, stamped, tenant_id=tenant_id)
    store.create_task_attempt(
        task_id=stamped.id,
        attempt_no=1,
        status="queued",
        error=f"runtime adapter enqueue for {instance.id}",
        finished=False,
    )

    execution = store.create_agent_execution(
        tenant_id=tenant_id,
        agent_instance_id=instance.id,
        orchestration_run_id=orchestration_run_id,
        assignment_id=assignment.id if assignment else None,
        platform_task_id=stamped.id,
        queue_job_id=stamped.id,
        repository=resolved_repo,
        mode=resolved_mode,
        status="QUEUED",
        adapter=ADAPTER_CLI,
        created_by=created_by,
    )
    from issue_fix_bot.platform.sandbox_manager import allocate_sandbox_for_execution

    sandbox = allocate_sandbox_for_execution(
        store,
        tenant_id=tenant_id,
        execution=execution,
        repo_root=repo_root,
        created_by=created_by,
    )
    # Bind independent sandbox identity into the queued job (EXE-021).
    from issue_fix_bot.platform.correlation import get_correlation_id, new_correlation_id

    payload_extra = {
        "sandbox_id": sandbox.id,
        "sandbox_workspace": sandbox.workspace_path,
        "sandbox_mode": sandbox.mode,
        "sandbox_base_commit": (
            sandbox.hardening.get("base_commit")
            if isinstance(sandbox.hardening, dict)
            else None
        ),
        "agent_execution_id": execution.id,
        "correlation_id": get_correlation_id() or new_correlation_id(),
    }
    stamped.client_payload = {**dict(stamped.client_payload or {}), **payload_extra}
    queue.save(stamped)
    updated_instance = store.update_agent_instance_status(
        tenant_id=tenant_id,
        instance_id=instance.id,
        status="RUNNING",
    )
    assert updated_instance is not None
    if assignment is not None:
        assignment = store.update_orchestration_assignment_status(
            tenant_id=tenant_id,
            assignment_id=assignment.id,
            status="RUNNING",
        )
        if orchestration_run_id:
            store.append_orchestration_event(
                tenant_id=tenant_id,
                run_id=orchestration_run_id,
                event_type="assignment_enqueued",
                message=f"Queued {role or 'agent'} via {ADAPTER_CLI}",
                detail={
                    "assignment_id": assignment.id if assignment else None,
                    "agent_instance_id": instance.id,
                    "execution_id": execution.id,
                    "platform_task_id": stamped.id,
                    "sandbox_id": sandbox.id,
                    "mode": resolved_mode,
                    "repository": resolved_repo,
                },
            )

    return ExecuteResult(
        execution=execution,
        task=task,
        instance=updated_instance,
        assignment=assignment,
        queue_job_id=stamped.id,
        mode=resolved_mode,
        repository=resolved_repo,
        sandbox=sandbox,
    )


def start_ready_assignments(
    store: PlatformStore,
    *,
    tenant_id: int,
    run_id: str,
    repo_root: Path,
    created_by: int | None = None,
    env: dict[str, str] | None = None,
    max_to_start: int | None = None,
) -> list[ExecuteResult]:
    """Enqueue READY assignments for a RUNNING orchestration (respect concurrency)."""
    run = store.get_orchestration_run(tenant_id=tenant_id, run_id=run_id)
    if run is None:
        raise ValueError("orchestration_not_found")
    if run.status != "RUNNING":
        return []

    assignments = store.list_orchestration_assignments(tenant_id=tenant_id, run_id=run_id)
    by_task = {a.plan_task_id: a for a in assignments if a.plan_task_id}
    ready = [
        a
        for a in assignments
        if a.status == "READY" and a.agent_instance_id
    ]
    ready.sort(key=lambda a: (a.parallel_group, a.sort_order, a.created_at))

    running = sum(1 for a in assignments if a.status == "RUNNING")
    budget = max(0, int(run.max_concurrency) - running)
    if max_to_start is not None:
        budget = min(budget, max(0, int(max_to_start)))

    results: list[ExecuteResult] = []
    for assignment in ready:
        if len(results) >= budget:
            break
        deps_ok = True
        for dep in assignment.depends_on:
            dep_asg = by_task.get(dep)
            if dep_asg is None:
                continue
            if dep_asg.status != "SUCCEEDED":
                deps_ok = False
                break
        if not deps_ok:
            continue
        try:
            results.append(
                execute_agent_instance(
                    store,
                    tenant_id=tenant_id,
                    instance_id=assignment.agent_instance_id or "",
                    repo_root=repo_root,
                    assignment_id=assignment.id,
                    orchestration_run_id=run_id,
                    created_by=created_by,
                    env=env,
                )
            )
        except ValueError as exc:
            code = str(exc) or "execute_failed"
            store.append_orchestration_event(
                tenant_id=tenant_id,
                run_id=run_id,
                event_type="assignment_enqueue_denied",
                message=f"Assignment {assignment.id} 未能入队：{code}",
                detail={
                    "assignment_id": assignment.id,
                    "agent_instance_id": assignment.agent_instance_id,
                    "error": code,
                },
            )
            # Skip assignments that lack repository / are not executable / policy denied
            continue
    return results
