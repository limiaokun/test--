from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from issue_fix_bot.github_app import (
    load_app_credentials_from_env,
    list_installed_repositories,
)
from issue_fix_bot.platform.artifacts import read_artifact_bytes, summarize_from_artifacts
from issue_fix_bot.platform.bootstrap import create_platform
from issue_fix_bot.platform.config import PlatformSettings
from issue_fix_bot.platform.oauth import (
    build_authorize_url,
    exchange_code_for_token,
    fetch_github_user,
    github_app_install_url,
    new_oauth_state,
    oauth_error_html,
    safe_oauth_error,
)
from issue_fix_bot.platform.session import (
    build_clear_cookie,
    build_set_cookie,
    session_id_from_headers,
)
from issue_fix_bot.platform.store import PlatformStore, SessionRow, TenantRow, UserRow
from issue_fix_bot.platform.audit import audit_to_dict, record_audit
from issue_fix_bot.platform.correlation import (
    get_correlation_id,
    reset_correlation_id,
    resolve_correlation_id,
    set_correlation_id,
)
from issue_fix_bot.platform.overview import build_overview
from issue_fix_bot.platform.provider_config import provider_public_dict, upsert_from_payload
from issue_fix_bot.platform.tasks import parse_client_payload, task_to_dict

_TASK_ID_RE = re.compile(r"^/api/tasks/([^/]+)$")
_TASK_ARTIFACT_RE = re.compile(r"^/api/tasks/([^/]+)/artifacts/([^/]+)$")
_TASK_RETRY_RE = re.compile(r"^/api/tasks/([^/]+)/retry$")
_TASK_CANCEL_RE = re.compile(r"^/api/tasks/([^/]+)/cancel$")
_TASK_SYNC_RE = re.compile(r"^/api/tasks/([^/]+)/sync-artifacts$")
_TASK_RECOVER_RE = re.compile(r"^/api/tasks/([^/]+)/recover$")
_TASKS_RECOVER_STALE = "/api/tasks/recover-stale"
_PROJECT_ID_RE = re.compile(r"^/api/projects/(\d+)$")
_REQUIREMENT_ID_RE = re.compile(r"^/api/requirements/([^/]+)$")
_CONTEXT_ID_RE = re.compile(r"^/api/contexts/([^/]+)$")
_CONTEXT_VERSION_RE = re.compile(r"^/api/contexts/([^/]+)/versions/([^/]+)$")
_CONTEXT_CONFIRM_RE = re.compile(
    r"^/api/contexts/([^/]+)/versions/([^/]+)/confirm$"
)
_PLAN_ID_RE = re.compile(r"^/api/plans/([^/]+)$")
_DECISION_ID_RE = re.compile(r"^/api/decisions/([^/]+)$")
_DECISION_RESOLVE_RE = re.compile(r"^/api/decisions/([^/]+)/resolve$")
_AGENT_TEMPLATE_ID_RE = re.compile(r"^/api/agents/templates/([^/]+)$")
_AGENT_INSTANCE_ID_RE = re.compile(r"^/api/agents/instances/([^/]+)$")
_AGENT_INSTANCE_EXECUTE_RE = re.compile(
    r"^/api/agents/instances/([^/]+)/execute$"
)
_AGENT_EXECUTION_ID_RE = re.compile(r"^/api/agents/executions/([^/]+)$")
_AGENT_EXECUTION_CANCEL_RE = re.compile(
    r"^/api/agents/executions/([^/]+)/cancel$"
)
_SANDBOX_ID_RE = re.compile(r"^/api/sandboxes/([^/]+)$")
_SANDBOX_RELEASE_RE = re.compile(r"^/api/sandboxes/([^/]+)/release$")
_INTEGRATION_ID_RE = re.compile(r"^/api/integrations/([^/]+)$")
_INTEGRATION_ACTION_RE = re.compile(
    r"^/api/integrations/([^/]+)/(collect|apply|quality|deliver|start|complete|fail|cancel)$"
)
_DELIVERY_ID_RE = re.compile(r"^/api/deliveries/([^/]+)$")
_DELIVERY_PUBLISH_RE = re.compile(r"^/api/deliveries/([^/]+)/publish$")
_WORKFLOW_ID_RE = re.compile(r"^/api/workflows/([^/]+)$")
_WORKFLOW_ACTION_RE = re.compile(
    r"^/api/workflows/([^/]+)/(start|pause|resume|cancel|advance)$"
)
_SKILL_ID_RE = re.compile(r"^/api/skills/([^/]+)$")
_TRACE_ID_RE = re.compile(r"^/api/traces/([^/]+)$")
_SKILL_ACTION_RE = re.compile(
    r"^/api/skills/([^/]+)/(publish|enable|disable|grant|revoke)$"
)
_AGENT_TEMPLATE_SKILLS_RE = re.compile(
    r"^/api/agents/templates/([^/]+)/skills$"
)
_ORCH_ID_RE = re.compile(r"^/api/orchestrations/([^/]+)$")
_ORCH_ACTION_RE = re.compile(r"^/api/orchestrations/([^/]+)/(start|pause|resume|cancel|complete|replan|tick)$")
_ASSIGNMENT_ID_RE = re.compile(r"^/api/assignments/([^/]+)$")
_ASSIGNMENT_ACTION_RE = re.compile(r"^/api/assignments/([^/]+)/(cancel)$")

_ALLOWED_REQ_TYPES = {"Feature", "Bug", "Chore", "Docs", "Refactor", "Other"}
_ALLOWED_REQ_PRIORITIES = {"low", "medium", "high", "critical"}
_ALLOWED_REQ_STATUSES = {
    "NEW",
    "TRIAGED",
    "PLANNED",
    "IN_PROGRESS",
    "DONE",
    "CANCELLED",
}


def _project_dict(project) -> dict[str, Any]:
    return {
        "id": project.id,
        "tenant_id": project.tenant_id,
        "workspace_id": project.tenant_id,  # alias: tenant == workspace in V1
        "slug": project.slug,
        "name": project.name,
        "description": project.description,
        "archived": project.archived,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
    }


def _requirement_dict(req) -> dict[str, Any]:
    return {
        "id": req.id,
        "tenant_id": req.tenant_id,
        "workspace_id": req.tenant_id,
        "project_id": req.project_id,
        "repository": req.repository,
        "title": req.title,
        "description": req.description,
        "req_type": req.req_type,
        "priority": req.priority,
        "status": req.status,
        "source_type": req.source_type,
        "source_external_id": req.source_external_id,
        "source_url": req.source_url,
        "created_by": req.created_by,
        "created_at": req.created_at,
        "updated_at": req.updated_at,
    }


def _context_dict(context) -> dict[str, Any]:
    return {
        "id": context.id,
        "tenant_id": context.tenant_id,
        "workspace_id": context.tenant_id,
        "project_id": context.project_id,
        "repository": context.repository,
        "status": context.status,
        "current_version_id": context.current_version_id,
        "created_at": context.created_at,
        "updated_at": context.updated_at,
    }


def _context_version_dict(version) -> dict[str, Any]:
    return {
        "id": version.id,
        "context_id": version.context_id,
        "tenant_id": version.tenant_id,
        "workspace_id": version.tenant_id,
        "project_id": version.project_id,
        "version_no": version.version_no,
        "status": version.status,
        "commit_sha": version.commit_sha,
        "scanner_version": version.scanner_version,
        "package": version.package,
        "sources": version.sources,
        "notes": version.notes,
        "created_by": version.created_by,
        "confirmed_by": version.confirmed_by,
        "confirmed_at": version.confirmed_at,
        "created_at": version.created_at,
        "updated_at": version.updated_at,
    }


def _plan_dict(plan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "tenant_id": plan.tenant_id,
        "workspace_id": plan.tenant_id,
        "project_id": plan.project_id,
        "requirement_id": plan.requirement_id,
        "context_version_id": plan.context_version_id,
        "title": plan.title,
        "goal": plan.goal,
        "scope": plan.scope,
        "tech_approach": plan.tech_approach,
        "risk_level": plan.risk_level,
        "risk_reason": plan.risk_reason,
        "risk_confidence": plan.risk_confidence,
        "policy_decision": plan.policy_decision,
        "policy_evidence": plan.policy_evidence,
        "status": plan.status,
        "version_no": plan.version_no,
        "estimated_cost_usd": plan.estimated_cost_usd,
        "created_by": plan.created_by,
        "created_at": plan.created_at,
        "updated_at": plan.updated_at,
    }


def _plan_task_dict(task) -> dict[str, Any]:
    return {
        "id": task.id,
        "plan_id": task.plan_id,
        "tenant_id": task.tenant_id,
        "title": task.title,
        "description": task.description,
        "acceptance": task.acceptance,
        "suggested_role": task.suggested_role,
        "depends_on": task.depends_on,
        "affected_paths": task.affected_paths,
        "sort_order": task.sort_order,
        "status": task.status,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def _decision_dict(decision) -> dict[str, Any]:
    return {
        "id": decision.id,
        "tenant_id": decision.tenant_id,
        "workspace_id": decision.tenant_id,
        "project_id": decision.project_id,
        "plan_id": decision.plan_id,
        "plan_version_no": decision.plan_version_no,
        "status": decision.status,
        "risk_level": decision.risk_level,
        "action_summary": decision.action_summary,
        "policy_decision": decision.policy_decision,
        "rationale": decision.rationale,
        "decision_reason": decision.decision_reason,
        "decided_by": decision.decided_by,
        "decided_at": decision.decided_at,
        "expires_at": decision.expires_at,
        "created_by": decision.created_by,
        "created_at": decision.created_at,
        "updated_at": decision.updated_at,
    }


def _agent_template_dict(template) -> dict[str, Any]:
    return {
        "id": template.id,
        "tenant_id": template.tenant_id,
        "workspace_id": template.tenant_id,
        "slug": template.slug,
        "name": template.name,
        "description": template.description,
        "role": template.role,
        "enabled": template.enabled,
        "builtin": template.builtin,
        "created_at": template.created_at,
        "updated_at": template.updated_at,
    }


def _agent_template_version_dict(version) -> dict[str, Any]:
    return {
        "id": version.id,
        "template_id": version.template_id,
        "tenant_id": version.tenant_id,
        "workspace_id": version.tenant_id,
        "version_no": version.version_no,
        "status": version.status,
        "prompt": version.prompt,
        "model": version.model,
        "capabilities": version.capabilities,
        "tools": version.tools,
        "max_steps": version.max_steps,
        "timeout_seconds": version.timeout_seconds,
        "cost_limit": version.cost_limit,
        "created_by": version.created_by,
        "created_at": version.created_at,
        "updated_at": version.updated_at,
    }


def _agent_instance_dict(instance) -> dict[str, Any]:
    return {
        "id": instance.id,
        "tenant_id": instance.tenant_id,
        "workspace_id": instance.tenant_id,
        "project_id": instance.project_id,
        "plan_id": instance.plan_id,
        "plan_task_id": instance.plan_task_id,
        "template_id": instance.template_id,
        "template_version_id": instance.template_version_id,
        "name": instance.name,
        "status": instance.status,
        "prompt_override": instance.prompt_override,
        "model_override": instance.model_override,
        "created_by": instance.created_by,
        "created_at": instance.created_at,
        "updated_at": instance.updated_at,
    }


def _orchestration_dict(run) -> dict[str, Any]:
    return {
        "id": run.id,
        "tenant_id": run.tenant_id,
        "workspace_id": run.tenant_id,
        "project_id": run.project_id,
        "plan_id": run.plan_id,
        "requirement_id": run.requirement_id,
        "trace_id": run.trace_id,
        "status": run.status,
        "team_plan": run.team_plan,
        "replan_count": run.replan_count,
        "max_agents": run.max_agents,
        "max_replans": run.max_replans,
        "max_concurrency": run.max_concurrency,
        "last_error": run.last_error,
        "created_by": run.created_by,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }


def _orchestration_assignment_dict(assignment) -> dict[str, Any]:
    return {
        "id": assignment.id,
        "run_id": assignment.run_id,
        "tenant_id": assignment.tenant_id,
        "plan_task_id": assignment.plan_task_id,
        "agent_instance_id": assignment.agent_instance_id,
        "template_id": assignment.template_id,
        "role": assignment.role,
        "parallel_group": assignment.parallel_group,
        "depends_on": assignment.depends_on,
        "status": assignment.status,
        "status_alias": (
            "ASSIGNED" if assignment.status == "READY" else assignment.status
        ),
        "sort_order": assignment.sort_order,
        "priority": getattr(assignment, "priority", 0) or 0,
        "required_capabilities": list(
            getattr(assignment, "required_capabilities", None) or []
        ),
        "retry_count": getattr(assignment, "retry_count", 0) or 0,
        "max_retries": getattr(assignment, "max_retries", 2) or 2,
        "failure_reason": getattr(assignment, "failure_reason", None),
        "dispatch_attempt_id": getattr(assignment, "dispatch_attempt_id", None),
        "queue_job_id": getattr(assignment, "queue_job_id", None),
        "platform_task_id": getattr(assignment, "platform_task_id", None),
        "completion_execution_id": getattr(
            assignment, "completion_execution_id", None
        ),
        "concurrency_released": getattr(assignment, "concurrency_released", 0) or 0,
        "queued_at": getattr(assignment, "queued_at", None),
        "started_at": getattr(assignment, "started_at", None),
        "completed_at": getattr(assignment, "completed_at", None),
        "created_at": assignment.created_at,
        "updated_at": assignment.updated_at,
    }


def _orchestration_event_dict(event) -> dict[str, Any]:
    return {
        "id": event.id,
        "run_id": event.run_id,
        "tenant_id": event.tenant_id,
        "event_type": event.event_type,
        "message": event.message,
        "detail": event.detail,
        "created_at": event.created_at,
    }


def _agent_execution_dict(execution) -> dict[str, Any]:
    return {
        "id": execution.id,
        "tenant_id": execution.tenant_id,
        "workspace_id": execution.tenant_id,
        "agent_instance_id": execution.agent_instance_id,
        "orchestration_run_id": execution.orchestration_run_id,
        "assignment_id": execution.assignment_id,
        "platform_task_id": execution.platform_task_id,
        "queue_job_id": execution.queue_job_id,
        "repository": execution.repository,
        "mode": execution.mode,
        "status": execution.status,
        "adapter": execution.adapter,
        "error": execution.error,
        "created_by": execution.created_by,
        "started_at": execution.started_at,
        "finished_at": execution.finished_at,
        "created_at": execution.created_at,
        "updated_at": execution.updated_at,
    }


def _sandbox_instance_dict(sandbox) -> dict[str, Any]:
    return {
        "id": sandbox.id,
        "tenant_id": sandbox.tenant_id,
        "workspace_id": sandbox.tenant_id,
        "agent_execution_id": sandbox.agent_execution_id,
        "platform_task_id": sandbox.platform_task_id,
        "lease_id": sandbox.lease_id,
        "mode": sandbox.mode,
        "status": sandbox.status,
        "repository": sandbox.repository,
        "workspace_path": sandbox.workspace_path,
        "image": sandbox.image,
        "hardening": sandbox.hardening,
        "error": sandbox.error,
        "created_by": sandbox.created_by,
        "started_at": sandbox.started_at,
        "released_at": sandbox.released_at,
        "created_at": sandbox.created_at,
        "updated_at": sandbox.updated_at,
    }


def _integration_run_dict(run) -> dict[str, Any]:
    return {
        "id": run.id,
        "tenant_id": run.tenant_id,
        "workspace_id": run.tenant_id,
        "project_id": run.project_id,
        "orchestration_run_id": run.orchestration_run_id,
        "plan_id": run.plan_id,
        "repository": run.repository,
        "status": run.status,
        "base_sha": run.base_sha,
        "result_summary": run.result_summary,
        "error": run.error,
        "created_by": run.created_by,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }


def _integration_patch_dict(patch) -> dict[str, Any]:
    return {
        "id": patch.id,
        "integration_run_id": patch.integration_run_id,
        "tenant_id": patch.tenant_id,
        "agent_execution_id": patch.agent_execution_id,
        "platform_task_id": patch.platform_task_id,
        "role": patch.role,
        "patch_ref": patch.patch_ref,
        "status": patch.status,
        "conflict_paths": patch.conflict_paths,
        "notes": patch.notes,
        "apply_mode": getattr(patch, "apply_mode", None),
        "content_sha256": getattr(patch, "content_sha256", None),
        "validation_status": getattr(patch, "validation_status", None),
        "base_sha": getattr(patch, "base_sha", None),
        "file_changes": getattr(patch, "file_changes", None) or [],
        "created_at": patch.created_at,
        "updated_at": patch.updated_at,
    }


def _delivery_record_dict(delivery) -> dict[str, Any]:
    return {
        "id": delivery.id,
        "tenant_id": delivery.tenant_id,
        "workspace_id": delivery.tenant_id,
        "integration_run_id": delivery.integration_run_id,
        "orchestration_run_id": delivery.orchestration_run_id,
        "repository": delivery.repository,
        "status": delivery.status,
        "delivery_kind": delivery.delivery_kind,
        "branch": delivery.branch,
        "pull_request_url": delivery.pull_request_url,
        "summary": delivery.summary,
        "detail": delivery.detail,
        "created_by": delivery.created_by,
        "created_at": delivery.created_at,
        "updated_at": delivery.updated_at,
    }


def _quality_run_dict(run) -> dict[str, Any]:
    return {
        "id": run.id,
        "tenant_id": run.tenant_id,
        "workspace_id": run.tenant_id,
        "integration_run_id": run.integration_run_id,
        "status": run.status,
        "command": run.command,
        "returncode": run.returncode,
        "output": run.output,
        "detail": run.detail,
        "created_by": run.created_by,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }


def _workflow_run_dict(run) -> dict[str, Any]:
    return {
        "id": run.id,
        "tenant_id": run.tenant_id,
        "workspace_id": run.tenant_id,
        "definition_id": run.definition_id,
        "version_id": run.version_id,
        "orchestration_run_id": run.orchestration_run_id,
        "status": run.status,
        "current_step_id": run.current_step_id,
        "error": run.error,
        "detail": run.detail,
        "created_by": run.created_by,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "created_at": run.created_at,
        "updated_at": run.updated_at,
    }


def _skill_dict(skill) -> dict[str, Any]:
    return {
        "id": skill.id,
        "tenant_id": skill.tenant_id,
        "workspace_id": skill.tenant_id,
        "slug": skill.slug,
        "name": skill.name,
        "description": skill.description,
        "source": skill.source,
        "source_ref": skill.source_ref,
        "enabled": skill.enabled,
        "builtin": skill.builtin,
        "created_by": skill.created_by,
        "created_at": skill.created_at,
        "updated_at": skill.updated_at,
    }


def _skill_version_dict(version) -> dict[str, Any]:
    return {
        "id": version.id,
        "skill_id": version.skill_id,
        "tenant_id": version.tenant_id,
        "version_no": version.version_no,
        "status": version.status,
        "content": version.content,
        "checksum": version.checksum,
        "scan_status": version.scan_status,
        "scan_notes": version.scan_notes,
        "created_by": version.created_by,
        "created_at": version.created_at,
    }


def _skill_grant_dict(grant) -> dict[str, Any]:
    return {
        "id": grant.id,
        "tenant_id": grant.tenant_id,
        "skill_id": grant.skill_id,
        "template_id": grant.template_id or None,
        "created_by": grant.created_by,
        "created_at": grant.created_at,
    }


def _loaded_skill_dict(loaded) -> dict[str, Any]:
    return {
        "skill": _skill_dict(loaded.skill),
        "version": _skill_version_dict(loaded.version),
    }


def _workflow_step_dict(step) -> dict[str, Any]:
    return {
        "id": step.id,
        "run_id": step.run_id,
        "tenant_id": step.tenant_id,
        "node_id": step.node_id,
        "kind": step.kind,
        "sort_order": step.sort_order,
        "status": step.status,
        "assignment_id": step.assignment_id,
        "agent_instance_id": step.agent_instance_id,
        "detail": step.detail,
        "error": step.error,
        "started_at": step.started_at,
        "finished_at": step.finished_at,
        "created_at": step.created_at,
        "updated_at": step.updated_at,
    }


def _repo_dict(repo) -> dict[str, Any]:
    return {
        "id": repo.id,
        "full_name": repo.full_name,
        "private": repo.private,
        "enabled": repo.enabled,
        "installation_id": repo.installation_id,
        "default_branch": repo.default_branch,
        "project_id": repo.project_id,
    }


def _repositories_with_stats(
    store: PlatformStore, *, tenant_id: int
) -> list[dict[str, Any]]:
    stats = store.task_stats_by_repository(tenant_id=tenant_id)
    empty = {"task_count": 0, "active_task_count": 0, "last_task_at": None}
    rows: list[dict[str, Any]] = []
    for repo in store.list_repositories(tenant_id):
        row = _repo_dict(repo)
        row.update(stats.get(repo.full_name, empty))
        rows.append(row)
    return rows


def _tasks_with_recovery(
    store: PlatformStore, tasks, *, repo_root: Path
) -> list[dict[str, Any]]:
    from issue_fix_bot.platform.recovery import describe_task_recovery
    from issue_fix_bot.queue import create_job_queue, load_queue_settings

    queue = create_job_queue(load_queue_settings(repo_root=repo_root))
    rows: list[dict[str, Any]] = []
    for task in tasks:
        row = task_to_dict(task)
        row["recovery"] = describe_task_recovery(task, queue)
        rows.append(row)
    return rows


def _model_settings_payload(
    store: PlatformStore, *, tenant_id: int, settings
) -> dict[str, Any]:
    return provider_public_dict(
        store.get_provider_config(tenant_id),
        config_secret=settings.config_secret,
    )


@dataclass(frozen=True)
class PlatformContext:
    settings: PlatformSettings
    store: PlatformStore
    user: UserRow | None
    tenant: TenantRow | None
    session: SessionRow | None


@dataclass(frozen=True)
class PlatformResponse:
    status: int
    body: bytes
    content_type: str = "application/json; charset=utf-8"
    headers: dict[str, str] | None = None
    # if set, handler should redirect
    redirect_to: str | None = None


JsonDumps = Callable[[Any], str]


def _json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def resolve_context(
    *,
    settings: PlatformSettings,
    store: PlatformStore,
    headers: dict[str, str],
) -> PlatformContext:
    session = None
    user = None
    tenant = None
    sid = session_id_from_headers(headers, settings)
    if sid:
        session = store.get_session(sid)
        if session:
            user = store.get_user(session.user_id)
            tenant = store.primary_tenant_for_user(session.user_id)
            if tenant is None or tenant.id != session.tenant_id:
                # stale membership
                store.delete_session(sid)
                session = None
                user = None
                tenant = None
    return PlatformContext(
        settings=settings, store=store, user=user, tenant=tenant, session=session
    )


def require_user(ctx: PlatformContext) -> PlatformResponse | None:
    if ctx.user is None or ctx.tenant is None or ctx.session is None:
        return PlatformResponse(401, _json_bytes({"error": "unauthorized", "login_required": True}))
    return None


def platform_me_payload(ctx: PlatformContext) -> dict[str, Any]:
    installations = (
        ctx.store.list_installations(ctx.tenant.id) if ctx.tenant else []
    )
    repos = ctx.store.list_repositories(ctx.tenant.id) if ctx.tenant else []
    return {
        "authenticated": ctx.user is not None,
        "oauth_configured": ctx.settings.oauth_configured,
        "user": None
        if ctx.user is None
        else {
            "id": ctx.user.id,
            "login": ctx.user.login,
            "name": ctx.user.name,
            "avatar_url": ctx.user.avatar_url,
        },
        "tenant": None
        if ctx.tenant is None
        else {"id": ctx.tenant.id, "slug": ctx.tenant.slug, "name": ctx.tenant.name},
        "workspace": None
        if ctx.tenant is None
        else {
            "id": ctx.tenant.id,
            "slug": ctx.tenant.slug,
            "name": ctx.tenant.name,
        },
        "projects": (
            [_project_dict(p) for p in ctx.store.list_projects(ctx.tenant.id)]
            if ctx.tenant
            else []
        ),
        "github": {
            "app_install_url": github_app_install_url(ctx.settings),
            "installations": [
                {
                    "installation_id": item.installation_id,
                    "account_login": item.account_login,
                    "account_type": item.account_type,
                }
                for item in installations
            ],
            "connected": bool(installations),
        },
        "repositories": [_repo_dict(repo) for repo in repos],
        "onboarding": {
            "needs_login": ctx.user is None,
            "needs_app": ctx.user is not None and not installations,
            "needs_repo": ctx.user is not None
            and bool(installations)
            and not repos,
            "complete": ctx.user is not None
            and bool(installations)
            and bool(repos),
        },
    }


def _attach_correlation(
    response: PlatformResponse | None, correlation_id: str
) -> PlatformResponse | None:
    if response is None:
        return None
    headers = dict(response.headers or {})
    headers["X-Correlation-ID"] = correlation_id
    return PlatformResponse(
        status=response.status,
        body=response.body,
        content_type=response.content_type,
        headers=headers,
        redirect_to=response.redirect_to,
    )


def handle_platform_request(
    *,
    method: str,
    path: str,
    headers: dict[str, str],
    body: bytes,
    settings: PlatformSettings,
    store: PlatformStore,
    env: dict[str, str] | None = None,
    repo_root: Path | None = None,
) -> PlatformResponse | None:
    """Return response for platform routes; None if path is not a platform route."""
    correlation_id = resolve_correlation_id(headers)
    token = set_correlation_id(correlation_id)
    try:
        return _attach_correlation(
            _handle_platform_request_body(
                method=method,
                path=path,
                headers=headers,
                body=body,
                settings=settings,
                store=store,
                env=env,
                repo_root=repo_root,
            ),
            correlation_id,
        )
    finally:
        reset_correlation_id(token)


def _handle_platform_request_body(
    *,
    method: str,
    path: str,
    headers: dict[str, str],
    body: bytes,
    settings: PlatformSettings,
    store: PlatformStore,
    env: dict[str, str] | None = None,
    repo_root: Path | None = None,
) -> PlatformResponse | None:
    parsed = urlparse(path)
    route = parsed.path
    query = parse_qs(parsed.query)
    ctx = resolve_context(settings=settings, store=store, headers=headers)
    root = Path(repo_root) if repo_root is not None else Path(settings.db_path).resolve().parent.parent

    if route.startswith("/api/validation"):
        from issue_fix_bot.platform.validation.http_routes import handle_validation_request

        return handle_validation_request(
            method=method,
            path=path,
            headers=headers,
            body=body,
            settings=settings,
            store=store,
            ctx=ctx,
            repo_root=root,
            env=env,
        )

    if method == "GET" and route == "/api/auth/me":
        return PlatformResponse(200, _json_bytes(platform_me_payload(ctx)))

    if method == "GET" and route == "/api/auth/login":
        if not settings.oauth_configured:
            return PlatformResponse(
                503,
                _json_bytes(
                    {
                        "error": "oauth_not_configured",
                        "hint": "Set ISSUE_FIX_BOT_OAUTH_CLIENT_ID/SECRET",
                    }
                ),
            )
        state = new_oauth_state()
        next_path = (query.get("next") or ["/onboarding"])[0]
        store.save_oauth_state(state, next_path=next_path)
        url = build_authorize_url(settings, state=state)
        return PlatformResponse(302, b"", redirect_to=url)

    if method == "GET" and route == "/api/setup/status":
        from issue_fix_bot.platform.setup_check import collect_setup_status

        status = collect_setup_status(
            settings=settings,
            store=store,
            env=env,
            repo_root=root,
            check_redis=True,
        )
        return PlatformResponse(200, _json_bytes(status.to_dict()))

    if method == "GET" and route == "/api/auth/recovery":
        # Ops recovery when server cannot reach github.com for token exchange.
        import hmac as _hmac
        import os as _os

        expected = (env or {}).get("ISSUE_FIX_BOT_LOGIN_RECOVERY_TOKEN") or ""
        if not expected.strip():
            expected = _os.environ.get("ISSUE_FIX_BOT_LOGIN_RECOVERY_TOKEN") or ""
        provided = (query.get("token") or [""])[0]
        if (
            not expected.strip()
            or not _hmac.compare_digest(provided, expected.strip())
        ):
            return PlatformResponse(
                403,
                oauth_error_html(
                    title="恢复登录未启用",
                    detail="需要有效的 ISSUE_FIX_BOT_LOGIN_RECOVERY_TOKEN。",
                ),
                content_type="text/html; charset=utf-8",
            )
        login = (query.get("login") or [""])[0].strip()
        user = store.get_user_by_login(login) if login else None
        if user is None:
            user = store.get_first_user()
        if user is None:
            return PlatformResponse(
                404,
                oauth_error_html(
                    title="无用户可恢复",
                    detail="数据库中还没有用户，请先打通 OAuth。",
                ),
                content_type="text/html; charset=utf-8",
            )
        tenant = store.primary_tenant_for_user(user.id)
        if tenant is None:
            return PlatformResponse(
                500,
                oauth_error_html(
                    title="租户缺失",
                    detail=f"用户 {user.login} 没有租户。",
                ),
                content_type="text/html; charset=utf-8",
            )
        session = store.create_session(
            user_id=user.id,
            tenant_id=tenant.id,
            ttl_hours=settings.session_ttl_hours,
        )
        record_audit(
            store,
            tenant_id=tenant.id,
            user_id=user.id,
            action="auth.recovery_login",
            resource_type="user",
            resource_id=str(user.id),
            detail={"login": user.login},
        )
        cookie = build_set_cookie(
            settings=settings,
            session_id=session.id,
            max_age_seconds=settings.session_ttl_hours * 3600,
        )
        return PlatformResponse(
            302,
            b"",
            redirect_to="/onboarding",
            headers={"Set-Cookie": cookie},
        )

    if method == "GET" and route == "/api/auth/callback":
        state = (query.get("state") or [""])[0]
        code = (query.get("code") or [""])[0]
        next_path = store.consume_oauth_state(state)
        if next_path is None or not code:
            return PlatformResponse(
                400,
                oauth_error_html(
                    title="登录状态无效",
                    detail="OAuth state 已失效或缺少 code，请重新登录。",
                ),
                content_type="text/html; charset=utf-8",
            )
        was_bootstrap = False
        try:
            token = exchange_code_for_token(settings, code=code)
            profile = fetch_github_user(token)
            from issue_fix_bot.platform.setup_check import (
                BootstrapDenied,
                assert_oauth_login_allowed,
            )

            try:
                assert_oauth_login_allowed(
                    store,
                    github_login=str(profile.get("login") or ""),
                    github_id=int(profile["id"]),
                    env=env,
                )
            except BootstrapDenied as denied:
                return PlatformResponse(
                    403,
                    oauth_error_html(
                        title="登录被拒绝",
                        detail=denied.message,
                    ),
                    content_type="text/html; charset=utf-8",
                )
            was_bootstrap = store.count_users() == 0
            user = store.upsert_user_from_github(profile)
            tenant = store.primary_tenant_for_user(user.id)
            if tenant is None:
                return PlatformResponse(
                    500,
                    oauth_error_html(
                        title="租户缺失",
                        detail="登录成功但未找到租户，请检查数据库初始化。",
                    ),
                    content_type="text/html; charset=utf-8",
                )
            session = store.create_session(
                user_id=user.id,
                tenant_id=tenant.id,
                ttl_hours=settings.session_ttl_hours,
            )
        except Exception as exc:  # noqa: BLE001
            return PlatformResponse(
                502,
                oauth_error_html(
                    title="GitHub 登录失败",
                    detail=safe_oauth_error(exc),
                ),
                content_type="text/html; charset=utf-8",
            )
        if was_bootstrap:
            record_audit(
                store,
                tenant_id=tenant.id,
                user_id=user.id,
                action="setup.bootstrap_admin",
                resource_type="user",
                resource_id=str(user.id),
                detail={"login": user.login, "role": "owner"},
            )
        record_audit(
            store,
            tenant_id=tenant.id,
            user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            detail={"login": user.login},
        )
        cookie = build_set_cookie(
            settings=settings,
            session_id=session.id,
            max_age_seconds=settings.session_ttl_hours * 3600,
        )
        dest = next_path if next_path.startswith("/") else "/onboarding"
        return PlatformResponse(
            302,
            b"",
            redirect_to=dest,
            headers={"Set-Cookie": cookie},
        )

    if method == "POST" and route == "/api/auth/logout":
        if ctx.session and ctx.tenant and ctx.user:
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="auth.logout",
                resource_type="user",
                resource_id=str(ctx.user.id),
                detail={"login": ctx.user.login},
            )
            store.delete_session(ctx.session.id)
        elif ctx.session:
            store.delete_session(ctx.session.id)
        return PlatformResponse(
            200,
            _json_bytes({"ok": True}),
            headers={"Set-Cookie": build_clear_cookie(settings=settings)},
        )

    if method == "GET" and route == "/api/github/install-url":
        denied = require_user(ctx)
        if denied:
            return denied
        url = github_app_install_url(settings)
        return PlatformResponse(
            200,
            _json_bytes({"url": url, "configured": url is not None}),
        )

    if method == "GET" and route == "/api/github/installation/callback":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        installation_id_raw = (query.get("installation_id") or [""])[0]
        if not installation_id_raw.isdigit():
            return PlatformResponse(400, _json_bytes({"error": "missing_installation_id"}))
        installation_id = int(installation_id_raw)
        account_login = None
        account_type = None
        # best-effort: pull account from App API via listing repos for this install
        try:
            creds = load_app_credentials_from_env(env)
            if creds is not None:
                from dataclasses import replace

                scoped = replace(creds, installation_id=installation_id)
                repos = list_installed_repositories(scoped)
                # account login unknown from InstalledRepository; keep None
                _ = repos
        except Exception:  # noqa: BLE001
            pass
        store.upsert_installation(
            tenant_id=ctx.tenant.id,
            installation_id=installation_id,
            account_login=account_login,
            account_type=account_type,
        )
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="github.installation_linked",
            resource_type="installation",
            resource_id=str(installation_id),
            detail={"account_login": account_login},
        )
        return PlatformResponse(
            302,
            b"",
            redirect_to="/onboarding?step=repos",
        )

    if method == "GET" and route == "/api/github/available-repos":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        installations = store.list_installations(ctx.tenant.id)
        if not installations:
            return PlatformResponse(200, _json_bytes({"repositories": [], "installations": []}))
        creds = load_app_credentials_from_env(env)
        if creds is None:
            return PlatformResponse(
                503,
                _json_bytes(
                    {
                        "error": "app_credentials_missing",
                        "hint": "Set ISSUE_FIX_BOT_APP_ID and ISSUE_FIX_BOT_APP_PRIVATE_KEY",
                    }
                ),
            )
        from dataclasses import replace

        available: list[dict[str, Any]] = []
        for inst in installations:
            scoped = replace(creds, installation_id=inst.installation_id)
            try:
                for repo in list_installed_repositories(scoped):
                    if repo.installation_id != inst.installation_id:
                        continue
                    available.append(
                        {
                            "full_name": repo.full_name,
                            "private": repo.private,
                            "default_branch": repo.default_branch,
                            "installation_id": inst.installation_id,
                        }
                    )
            except Exception as exc:  # noqa: BLE001
                available.append(
                    {
                        "error": str(exc),
                        "installation_id": inst.installation_id,
                    }
                )
        return PlatformResponse(200, _json_bytes({"repositories": available}))

    if method == "GET" and route == "/api/projects":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        include_archived = (query.get("include_archived") or [""])[0].lower() in {
            "1",
            "true",
            "yes",
        }
        projects = store.list_projects(
            ctx.tenant.id, include_archived=include_archived
        )
        return PlatformResponse(
            200, _json_bytes({"projects": [_project_dict(p) for p in projects]})
        )

    if method == "POST" and route == "/api/projects":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        name = str(payload.get("name") or "").strip()
        if not name:
            return PlatformResponse(400, _json_bytes({"error": "name_required"}))
        raw_slug = payload.get("slug")
        raw_desc = payload.get("description")
        project = store.create_project(
            tenant_id=ctx.tenant.id,
            name=name,
            slug=raw_slug if isinstance(raw_slug, str) else None,
            description=raw_desc if isinstance(raw_desc, str) else None,
        )
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="project.create",
            resource_type="project",
            resource_id=str(project.id),
            detail={"slug": project.slug, "name": project.name},
        )
        return PlatformResponse(200, _json_bytes({"ok": True, "project": _project_dict(project)}))

    project_match = _PROJECT_ID_RE.match(route)
    if project_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        project_id = int(project_match.group(1))
        project = store.get_project(tenant_id=ctx.tenant.id, project_id=project_id)
        if project is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            repos = store.list_repositories_for_project(
                tenant_id=ctx.tenant.id, project_id=project_id
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "project": _project_dict(project),
                        "repositories": [_repo_dict(r) for r in repos],
                    }
                ),
            )
        if method == "PATCH":
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
            updated = store.update_project(
                tenant_id=ctx.tenant.id,
                project_id=project_id,
                name=payload.get("name"),
                description=payload.get("description"),
                archived=payload.get("archived"),
            )
            assert updated is not None
            assert ctx.user is not None
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="project.update",
                resource_type="project",
                resource_id=str(project_id),
                detail={
                    "name": updated.name,
                    "archived": updated.archived,
                },
            )
            return PlatformResponse(
                200, _json_bytes({"ok": True, "project": _project_dict(updated)})
            )

    if method == "GET" and route == "/api/requirements":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        project_raw = (query.get("project_id") or [""])[0].strip()
        status_raw = (query.get("status") or [""])[0].strip()
        limit_raw = (query.get("limit") or ["50"])[0].strip()
        project_id = None
        if project_raw:
            try:
                project_id = int(project_raw)
            except ValueError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        try:
            limit = int(limit_raw or "50")
        except ValueError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_limit"}))
        requirements = store.list_requirements(
            ctx.tenant.id,
            project_id=project_id,
            status=status_raw or None,
            limit=limit,
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {"requirements": [_requirement_dict(r) for r in requirements]}
            ),
        )

    if method == "POST" and route == "/api/requirements":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        title = str(payload.get("title") or "").strip()
        if not title:
            return PlatformResponse(400, _json_bytes({"error": "title_required"}))
        raw_project = payload.get("project_id")
        if raw_project is None:
            project = store.ensure_default_project(ctx.tenant.id)
            project_id = project.id
        else:
            try:
                project_id = int(raw_project)
            except (TypeError, ValueError):
                return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        req_type = str(payload.get("req_type") or "Feature").strip() or "Feature"
        priority = str(payload.get("priority") or "medium").strip() or "medium"
        status = str(payload.get("status") or "NEW").strip() or "NEW"
        if req_type not in _ALLOWED_REQ_TYPES:
            return PlatformResponse(400, _json_bytes({"error": "invalid_req_type"}))
        if priority not in _ALLOWED_REQ_PRIORITIES:
            return PlatformResponse(400, _json_bytes({"error": "invalid_priority"}))
        if status not in _ALLOWED_REQ_STATUSES:
            return PlatformResponse(400, _json_bytes({"error": "invalid_status"}))
        raw_desc = payload.get("description")
        raw_repo = payload.get("repository")
        raw_source_type = payload.get("source_type")
        raw_source_external_id = payload.get("source_external_id")
        raw_source_url = payload.get("source_url")
        try:
            requirement = store.create_requirement(
                tenant_id=ctx.tenant.id,
                project_id=project_id,
                title=title,
                description=raw_desc if isinstance(raw_desc, str) else None,
                req_type=req_type,
                priority=priority,
                status=status,
                source_type=(
                    raw_source_type
                    if isinstance(raw_source_type, str) and raw_source_type.strip()
                    else "platform"
                ),
                source_external_id=(
                    raw_source_external_id
                    if isinstance(raw_source_external_id, str)
                    else None
                ),
                source_url=raw_source_url if isinstance(raw_source_url, str) else None,
                repository=raw_repo if isinstance(raw_repo, str) else None,
                created_by=ctx.user.id,
            )
        except ValueError as exc:
            code = str(exc) or "create_failed"
            status_code = 404 if code == "project_not_found" else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="requirement.create",
            resource_type="requirement",
            resource_id=requirement.id,
            detail={
                "title": requirement.title,
                "project_id": requirement.project_id,
                "status": requirement.status,
            },
        )
        return PlatformResponse(
            200,
            _json_bytes({"ok": True, "requirement": _requirement_dict(requirement)}),
        )

    requirement_match = _REQUIREMENT_ID_RE.match(route)
    if requirement_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        requirement_id = requirement_match.group(1)
        requirement = store.get_requirement(
            tenant_id=ctx.tenant.id, requirement_id=requirement_id
        )
        if requirement is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            return PlatformResponse(
                200, _json_bytes({"requirement": _requirement_dict(requirement)})
            )
        if method == "PATCH":
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
            req_type = payload.get("req_type")
            priority = payload.get("priority")
            status = payload.get("status")
            if req_type is not None and str(req_type) not in _ALLOWED_REQ_TYPES:
                return PlatformResponse(400, _json_bytes({"error": "invalid_req_type"}))
            if priority is not None and str(priority) not in _ALLOWED_REQ_PRIORITIES:
                return PlatformResponse(400, _json_bytes({"error": "invalid_priority"}))
            if status is not None and str(status) not in _ALLOWED_REQ_STATUSES:
                return PlatformResponse(400, _json_bytes({"error": "invalid_status"}))
            updated = store.update_requirement(
                tenant_id=ctx.tenant.id,
                requirement_id=requirement_id,
                title=payload.get("title") if "title" in payload else None,
                description=(
                    payload.get("description") if "description" in payload else None
                ),
                req_type=str(req_type) if req_type is not None else None,
                priority=str(priority) if priority is not None else None,
                status=str(status) if status is not None else None,
                repository=(
                    payload.get("repository") if "repository" in payload else None
                ),
            )
            assert updated is not None
            assert ctx.user is not None
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="requirement.update",
                resource_type="requirement",
                resource_id=requirement_id,
                detail={
                    "title": updated.title,
                    "status": updated.status,
                    "priority": updated.priority,
                },
            )
            return PlatformResponse(
                200,
                _json_bytes({"ok": True, "requirement": _requirement_dict(updated)}),
            )

    if method == "GET" and route == "/api/contexts":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        project_raw = (query.get("project_id") or [""])[0].strip()
        project_id = None
        if project_raw:
            try:
                project_id = int(project_raw)
            except ValueError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        contexts = store.list_project_contexts(ctx.tenant.id, project_id=project_id)
        return PlatformResponse(
            200, _json_bytes({"contexts": [_context_dict(c) for c in contexts]})
        )

    if method == "POST" and route == "/api/contexts/scan":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        try:
            project_id = int(payload.get("project_id"))
        except (TypeError, ValueError):
            return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        project = store.get_project(tenant_id=ctx.tenant.id, project_id=project_id)
        if project is None:
            return PlatformResponse(404, _json_bytes({"error": "project_not_found"}))
        raw_repo = payload.get("repository")
        repository = raw_repo.strip() if isinstance(raw_repo, str) and raw_repo.strip() else None
        if repository:
            repos = store.list_repositories(ctx.tenant.id)
            if not any(r.full_name == repository for r in repos):
                return PlatformResponse(400, _json_bytes({"error": "repository_not_bound"}))
        scan_root = payload.get("scan_root")
        from issue_fix_bot.platform.context_scan import (
            SCANNER_VERSION,
            package_from_metadata,
            scan_local_tree,
        )

        sources: list[dict[str, Any]] = []
        commit_sha = None
        if isinstance(scan_root, str) and scan_root.strip():
            try:
                package, sources, commit_sha = scan_local_tree(
                    Path(scan_root.strip()),
                    project_name=project.name,
                    repository=repository,
                )
            except ValueError as exc:
                return PlatformResponse(400, _json_bytes({"error": str(exc)}))
        else:
            default_branch = None
            if repository:
                for repo in store.list_repositories(ctx.tenant.id):
                    if repo.full_name == repository:
                        default_branch = repo.default_branch
                        break
            package = package_from_metadata(
                project_name=project.name,
                project_description=project.description,
                repository=repository,
                default_branch=default_branch,
            )
            sources = [
                {
                    "kind": "metadata",
                    "project_id": project_id,
                    "repository": repository,
                }
            ]
        try:
            context = store.ensure_project_context(
                tenant_id=ctx.tenant.id,
                project_id=project_id,
                repository=repository,
            )
            version = store.create_context_version(
                tenant_id=ctx.tenant.id,
                context_id=context.id,
                package=package,
                sources=sources,
                commit_sha=commit_sha,
                scanner_version=SCANNER_VERSION,
                created_by=ctx.user.id,
            )
            context = store.get_project_context(
                tenant_id=ctx.tenant.id, context_id=context.id
            )
        except ValueError as exc:
            return PlatformResponse(400, _json_bytes({"error": str(exc)}))
        assert context is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="context.scan",
            resource_type="context",
            resource_id=context.id,
            detail={
                "version_id": version.id,
                "repository": repository,
                "scanner_version": SCANNER_VERSION,
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "context": _context_dict(context),
                    "version": _context_version_dict(version),
                }
            ),
        )

    context_confirm = _CONTEXT_CONFIRM_RE.match(route)
    if context_confirm:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        context_id, version_id = context_confirm.group(1), context_confirm.group(2)
        if method != "POST":
            return PlatformResponse(405, _json_bytes({"error": "method_not_allowed"}))
        context = store.get_project_context(
            tenant_id=ctx.tenant.id, context_id=context_id
        )
        if context is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        try:
            version = store.confirm_context_version(
                tenant_id=ctx.tenant.id,
                version_id=version_id,
                confirmed_by=ctx.user.id,
            )
        except ValueError as exc:
            return PlatformResponse(400, _json_bytes({"error": str(exc)}))
        if version is None or version.context_id != context_id:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        context = store.get_project_context(
            tenant_id=ctx.tenant.id, context_id=context_id
        )
        assert context is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="context.confirm",
            resource_type="context_version",
            resource_id=version_id,
            detail={"context_id": context_id, "version_no": version.version_no},
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "context": _context_dict(context),
                    "version": _context_version_dict(version),
                }
            ),
        )

    context_version_match = _CONTEXT_VERSION_RE.match(route)
    if context_version_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        context_id, version_id = (
            context_version_match.group(1),
            context_version_match.group(2),
        )
        context = store.get_project_context(
            tenant_id=ctx.tenant.id, context_id=context_id
        )
        if context is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        version = store.get_context_version(
            tenant_id=ctx.tenant.id, version_id=version_id
        )
        if version is None or version.context_id != context_id:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            return PlatformResponse(
                200, _json_bytes({"version": _context_version_dict(version)})
            )
        if method == "PATCH":
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
            package = payload.get("package")
            if package is not None and not isinstance(package, dict):
                return PlatformResponse(400, _json_bytes({"error": "invalid_package"}))
            notes = payload.get("notes") if "notes" in payload else None
            commit_sha = payload.get("commit_sha") if "commit_sha" in payload else None
            try:
                updated = store.update_context_version(
                    tenant_id=ctx.tenant.id,
                    version_id=version_id,
                    package=package,
                    notes=notes if isinstance(notes, str) or notes is None else None,
                    commit_sha=(
                        commit_sha
                        if isinstance(commit_sha, str) or commit_sha is None
                        else None
                    ),
                )
            except ValueError as exc:
                return PlatformResponse(400, _json_bytes({"error": str(exc)}))
            assert updated is not None
            assert ctx.user is not None
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="context.version.update",
                resource_type="context_version",
                resource_id=version_id,
                detail={"context_id": context_id},
            )
            return PlatformResponse(
                200,
                _json_bytes({"ok": True, "version": _context_version_dict(updated)}),
            )

    context_match = _CONTEXT_ID_RE.match(route)
    if context_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        context_id = context_match.group(1)
        context = store.get_project_context(
            tenant_id=ctx.tenant.id, context_id=context_id
        )
        if context is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            versions = store.list_context_versions(
                tenant_id=ctx.tenant.id, context_id=context_id
            )
            current = None
            if context.current_version_id:
                current = store.get_context_version(
                    tenant_id=ctx.tenant.id,
                    version_id=context.current_version_id,
                )
            latest_draft = next((v for v in versions if v.status == "DRAFT"), None)
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "context": _context_dict(context),
                        "current_version": (
                            None if current is None else _context_version_dict(current)
                        ),
                        "latest_draft": (
                            None
                            if latest_draft is None
                            else _context_version_dict(latest_draft)
                        ),
                        "versions": [_context_version_dict(v) for v in versions],
                    }
                ),
            )

    if method == "GET" and route == "/api/plans":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        project_raw = (query.get("project_id") or [""])[0].strip()
        status_raw = (query.get("status") or [""])[0].strip()
        project_id = None
        if project_raw:
            try:
                project_id = int(project_raw)
            except ValueError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        plans = store.list_development_plans(
            ctx.tenant.id,
            project_id=project_id,
            status=status_raw or None,
        )
        return PlatformResponse(
            200, _json_bytes({"plans": [_plan_dict(p) for p in plans]})
        )

    if method == "POST" and route == "/api/plans":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        title = str(payload.get("title") or "").strip()
        if not title:
            return PlatformResponse(400, _json_bytes({"error": "title_required"}))
        try:
            project_id = int(payload.get("project_id"))
        except (TypeError, ValueError):
            return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        raw_tasks = payload.get("tasks") or []
        if raw_tasks and not isinstance(raw_tasks, list):
            return PlatformResponse(400, _json_bytes({"error": "invalid_tasks"}))
        estimated_cost_usd = None
        if payload.get("estimated_cost_usd") is not None:
            try:
                estimated_cost_usd = float(payload["estimated_cost_usd"])
            except (TypeError, ValueError):
                return PlatformResponse(
                    400, _json_bytes({"error": "invalid_estimated_cost"})
                )
        try:
            plan, plan_tasks, decision = store.create_development_plan(
                tenant_id=ctx.tenant.id,
                project_id=project_id,
                title=title,
                goal=payload.get("goal") if isinstance(payload.get("goal"), str) else None,
                scope=(
                    payload.get("scope") if isinstance(payload.get("scope"), str) else None
                ),
                tech_approach=(
                    payload.get("tech_approach")
                    if isinstance(payload.get("tech_approach"), str)
                    else None
                ),
                requirement_id=(
                    payload.get("requirement_id")
                    if isinstance(payload.get("requirement_id"), str)
                    else None
                ),
                context_version_id=(
                    payload.get("context_version_id")
                    if isinstance(payload.get("context_version_id"), str)
                    else None
                ),
                estimated_cost_usd=estimated_cost_usd,
                tasks=[t for t in raw_tasks if isinstance(t, dict)],
                created_by=ctx.user.id,
            )
        except ValueError as exc:
            code = str(exc) or "create_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="plan.create",
            resource_type="plan",
            resource_id=plan.id,
            detail={
                "status": plan.status,
                "risk_level": plan.risk_level,
                "policy_decision": plan.policy_decision,
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "plan": _plan_dict(plan),
                    "tasks": [_plan_task_dict(t) for t in plan_tasks],
                    "decision": None if decision is None else _decision_dict(decision),
                }
            ),
        )

    plan_match = _PLAN_ID_RE.match(route)
    if plan_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        plan_id = plan_match.group(1)
        plan = store.get_development_plan(tenant_id=ctx.tenant.id, plan_id=plan_id)
        if plan is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            tasks = store.list_plan_tasks(tenant_id=ctx.tenant.id, plan_id=plan_id)
            decisions = store.list_decisions(
                ctx.tenant.id, plan_id=plan_id, limit=20
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "plan": _plan_dict(plan),
                        "tasks": [_plan_task_dict(t) for t in tasks],
                        "decisions": [_decision_dict(d) for d in decisions],
                    }
                ),
            )

    if method == "GET" and route == "/api/decisions":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        status_raw = (query.get("status") or [""])[0].strip()
        decisions = store.list_decisions(
            ctx.tenant.id, status=status_raw or None
        )
        return PlatformResponse(
            200,
            _json_bytes({"decisions": [_decision_dict(d) for d in decisions]}),
        )

    decision_resolve = _DECISION_RESOLVE_RE.match(route)
    if decision_resolve:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        if method != "POST":
            return PlatformResponse(405, _json_bytes({"error": "method_not_allowed"}))
        decision_id = decision_resolve.group(1)
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        outcome = str(payload.get("outcome") or "").strip().upper()
        reason = payload.get("reason")
        try:
            decision, plan = store.resolve_decision(
                tenant_id=ctx.tenant.id,
                decision_id=decision_id,
                outcome=outcome,
                decided_by=ctx.user.id,
                decision_reason=reason if isinstance(reason, str) else None,
            )
        except ValueError as exc:
            code = str(exc) or "resolve_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="decision.resolve",
            resource_type="decision",
            resource_id=decision_id,
            detail={"outcome": outcome, "plan_id": plan.id, "plan_status": plan.status},
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "decision": _decision_dict(decision),
                    "plan": _plan_dict(plan),
                }
            ),
        )

    decision_match = _DECISION_ID_RE.match(route)
    if decision_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        decision = store.get_decision(
            tenant_id=ctx.tenant.id, decision_id=decision_match.group(1)
        )
        if decision is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            return PlatformResponse(
                200, _json_bytes({"decision": _decision_dict(decision)})
            )

    if method == "GET" and route == "/api/agents/templates":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        include_disabled = (query.get("include_disabled") or [""])[0].lower() in {
            "1",
            "true",
            "yes",
        }
        store.ensure_builtin_agent_templates(ctx.tenant.id)
        templates = store.list_agent_templates(
            ctx.tenant.id, include_disabled=include_disabled
        )
        return PlatformResponse(
            200,
            _json_bytes({"templates": [_agent_template_dict(t) for t in templates]}),
        )

    if method == "POST" and route == "/api/agents/templates":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        slug = str(payload.get("slug") or "").strip()
        name = str(payload.get("name") or "").strip()
        role = str(payload.get("role") or "custom").strip() or "custom"
        caps = payload.get("capabilities") or []
        tools = payload.get("tools") or []
        if not isinstance(caps, list) or not isinstance(tools, list):
            return PlatformResponse(400, _json_bytes({"error": "invalid_capabilities_or_tools"}))
        try:
            max_steps = (
                int(payload["max_steps"]) if payload.get("max_steps") is not None else None
            )
            timeout_seconds = (
                int(payload["timeout_seconds"])
                if payload.get("timeout_seconds") is not None
                else None
            )
        except (TypeError, ValueError):
            return PlatformResponse(400, _json_bytes({"error": "invalid_limits"}))
        try:
            template, version = store.create_agent_template(
                tenant_id=ctx.tenant.id,
                slug=slug,
                name=name,
                role=role,
                description=(
                    payload.get("description")
                    if isinstance(payload.get("description"), str)
                    else None
                ),
                prompt=payload.get("prompt") if isinstance(payload.get("prompt"), str) else None,
                model=payload.get("model") if isinstance(payload.get("model"), str) else None,
                capabilities=[str(c) for c in caps],
                tools=[str(t) for t in tools],
                max_steps=max_steps,
                timeout_seconds=timeout_seconds,
                created_by=ctx.user.id,
            )
        except ValueError as exc:
            return PlatformResponse(400, _json_bytes({"error": str(exc)}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="agent.template.create",
            resource_type="agent_template",
            resource_id=template.id,
            detail={"slug": template.slug, "role": template.role},
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "template": _agent_template_dict(template),
                    "version": _agent_template_version_dict(version),
                }
            ),
        )

    agent_template_match = _AGENT_TEMPLATE_ID_RE.match(route)
    if agent_template_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        template_id = agent_template_match.group(1)
        store.ensure_builtin_agent_templates(ctx.tenant.id)
        template = store.get_agent_template(
            tenant_id=ctx.tenant.id, template_id=template_id
        )
        if template is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            versions = store.list_agent_template_versions(
                tenant_id=ctx.tenant.id, template_id=template_id
            )
            latest = store.latest_active_template_version(
                tenant_id=ctx.tenant.id, template_id=template_id
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "template": _agent_template_dict(template),
                        "latest_version": (
                            None
                            if latest is None
                            else _agent_template_version_dict(latest)
                        ),
                        "versions": [
                            _agent_template_version_dict(v) for v in versions
                        ],
                    }
                ),
            )
        if method == "PATCH":
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
            if "enabled" not in payload:
                return PlatformResponse(400, _json_bytes({"error": "enabled_required"}))
            updated = store.set_agent_template_enabled(
                tenant_id=ctx.tenant.id,
                template_id=template_id,
                enabled=bool(payload.get("enabled")),
            )
            assert updated is not None
            assert ctx.user is not None
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="agent.template.update",
                resource_type="agent_template",
                resource_id=template_id,
                detail={"enabled": updated.enabled},
            )
            return PlatformResponse(
                200,
                _json_bytes({"ok": True, "template": _agent_template_dict(updated)}),
            )

    if method == "GET" and route == "/api/agents/instances":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        template_id = (query.get("template_id") or [""])[0].strip() or None
        instances = store.list_agent_instances(
            ctx.tenant.id, template_id=template_id
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {"instances": [_agent_instance_dict(i) for i in instances]}
            ),
        )

    if method == "POST" and route == "/api/agents/instances":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        template_id = str(payload.get("template_id") or "").strip()
        name = str(payload.get("name") or "").strip()
        if not template_id:
            return PlatformResponse(400, _json_bytes({"error": "template_id_required"}))
        project_id = None
        if payload.get("project_id") is not None:
            try:
                project_id = int(payload.get("project_id"))
            except (TypeError, ValueError):
                return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        try:
            instance = store.create_agent_instance(
                tenant_id=ctx.tenant.id,
                template_id=template_id,
                name=name,
                template_version_id=(
                    payload.get("template_version_id")
                    if isinstance(payload.get("template_version_id"), str)
                    else None
                ),
                project_id=project_id,
                plan_id=(
                    payload.get("plan_id")
                    if isinstance(payload.get("plan_id"), str)
                    else None
                ),
                plan_task_id=(
                    payload.get("plan_task_id")
                    if isinstance(payload.get("plan_task_id"), str)
                    else None
                ),
                prompt_override=(
                    payload.get("prompt_override")
                    if isinstance(payload.get("prompt_override"), str)
                    else None
                ),
                model_override=(
                    payload.get("model_override")
                    if isinstance(payload.get("model_override"), str)
                    else None
                ),
                created_by=ctx.user.id,
            )
        except ValueError as exc:
            code = str(exc) or "create_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="agent.instance.create",
            resource_type="agent_instance",
            resource_id=instance.id,
            detail={
                "template_id": instance.template_id,
                "template_version_id": instance.template_version_id,
            },
        )
        return PlatformResponse(
            200,
            _json_bytes({"ok": True, "instance": _agent_instance_dict(instance)}),
        )

    execute_match = _AGENT_INSTANCE_EXECUTE_RE.match(route)
    if method == "POST" and execute_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        instance_id = execute_match.group(1)
        repository = None
        mode = None
        issue_number = None
        assignment_id = None
        orchestration_run_id = None
        collect_only = False
        if body:
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
            if isinstance(payload.get("repository"), str):
                repository = payload.get("repository")
            if isinstance(payload.get("mode"), str):
                mode = payload.get("mode")
            if isinstance(payload.get("assignment_id"), str):
                assignment_id = payload.get("assignment_id")
            if isinstance(payload.get("orchestration_run_id"), str):
                orchestration_run_id = payload.get("orchestration_run_id")
            if payload.get("issue_number") is not None:
                try:
                    issue_number = int(payload.get("issue_number"))
                except (TypeError, ValueError):
                    return PlatformResponse(
                        400, _json_bytes({"error": "invalid_issue_number"})
                    )
            collect_only = bool(payload.get("collect_only"))
        from issue_fix_bot.platform.runtime_adapter import execute_agent_instance

        try:
            result = execute_agent_instance(
                store,
                tenant_id=ctx.tenant.id,
                instance_id=instance_id,
                repo_root=root,
                repository=repository,
                mode=mode,
                assignment_id=assignment_id,
                orchestration_run_id=orchestration_run_id,
                issue_number=issue_number,
                created_by=ctx.user.id,
                env=env,
                collect_only=collect_only,
            )
        except ValueError as exc:
            from issue_fix_bot.platform.execution_policy import policy_error_http_status

            code = str(exc) or "execute_failed"
            return PlatformResponse(
                policy_error_http_status(code),
                _json_bytes({"error": code, "enqueued": False}),
            )
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="agent.instance.execute",
            resource_type="agent_instance",
            resource_id=instance_id,
            detail={
                "execution_id": result.execution.id,
                "platform_task_id": result.queue_job_id,
                "mode": result.mode,
                "repository": result.repository,
                "enqueued": True,
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "execution": _agent_execution_dict(result.execution),
                    "instance": _agent_instance_dict(result.instance),
                    "assignment": (
                        _orchestration_assignment_dict(result.assignment)
                        if result.assignment
                        else None
                    ),
                    "task": task_to_dict(result.task) if result.task else None,
                    "sandbox": (
                        _sandbox_instance_dict(result.sandbox)
                        if result.sandbox
                        else None
                    ),
                }
            ),
        )

    if method == "GET" and route == "/api/agents/executions":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        instance_id = (query.get("agent_instance_id") or [""])[0].strip() or None
        run_id = (query.get("orchestration_run_id") or [""])[0].strip() or None
        template_id = (query.get("template_id") or [""])[0].strip() or None
        limit_raw = (query.get("limit") or ["50"])[0]
        try:
            limit = int(limit_raw)
        except ValueError:
            limit = 50
        executions = store.list_agent_executions(
            ctx.tenant.id,
            agent_instance_id=instance_id,
            orchestration_run_id=run_id,
            template_id=template_id,
            limit=limit,
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {"executions": [_agent_execution_dict(e) for e in executions]}
            ),
        )

    execution_cancel = _AGENT_EXECUTION_CANCEL_RE.match(route)
    if method == "POST" and execution_cancel:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        from issue_fix_bot.platform.execution_control import cancel_execution

        result = cancel_execution(
            store,
            tenant_id=ctx.tenant.id,
            execution_id=execution_cancel.group(1),
            repo_root=root,
            reason="cancelled from console",
        )
        if not result.get("ok"):
            return PlatformResponse(
                404, _json_bytes({"error": result.get("error") or "not_found"})
            )
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="execution.cancel",
            resource_type="agent_execution",
            resource_id=execution_cancel.group(1),
            detail=result,
        )
        return PlatformResponse(200, _json_bytes(result))

    execution_match = _AGENT_EXECUTION_ID_RE.match(route)
    if execution_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        execution = store.get_agent_execution(
            tenant_id=ctx.tenant.id, execution_id=execution_match.group(1)
        )
        if execution is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            return PlatformResponse(
                200, _json_bytes({"execution": _agent_execution_dict(execution)})
            )

    agent_instance_match = _AGENT_INSTANCE_ID_RE.match(route)
    if agent_instance_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        instance = store.get_agent_instance(
            tenant_id=ctx.tenant.id, instance_id=agent_instance_match.group(1)
        )
        if instance is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            executions = store.list_agent_executions(
                ctx.tenant.id, agent_instance_id=instance.id, limit=10
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "instance": _agent_instance_dict(instance),
                        "executions": [
                            _agent_execution_dict(e) for e in executions
                        ],
                    }
                ),
            )

    if method == "GET" and route == "/api/orchestrations":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        plan_id = (query.get("plan_id") or [""])[0].strip() or None
        status_raw = (query.get("status") or [""])[0].strip() or None
        runs = store.list_orchestration_runs(
            ctx.tenant.id, plan_id=plan_id, status=status_raw
        )
        return PlatformResponse(
            200,
            _json_bytes({"orchestrations": [_orchestration_dict(r) for r in runs]}),
        )

    if method == "POST" and route == "/api/orchestrations":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        plan_id = str(payload.get("plan_id") or "").strip()
        if not plan_id:
            return PlatformResponse(400, _json_bytes({"error": "plan_id_required"}))
        try:
            run, assignments, instances = store.create_orchestration_run(
                tenant_id=ctx.tenant.id,
                plan_id=plan_id,
                created_by=ctx.user.id,
                max_agents=payload.get("max_agents"),
                max_replans=payload.get("max_replans"),
                max_concurrency=payload.get("max_concurrency"),
            )
        except ValueError as exc:
            code = str(exc) or "create_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="orchestration.create",
            resource_type="orchestration",
            resource_id=run.id,
            detail={"plan_id": plan_id, "trace_id": run.trace_id, "status": run.status},
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "orchestration": _orchestration_dict(run),
                    "assignments": [
                        _orchestration_assignment_dict(a) for a in assignments
                    ],
                    "instances": [_agent_instance_dict(i) for i in instances],
                }
            ),
        )

    orch_action = _ORCH_ACTION_RE.match(route)
    if orch_action:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        if method != "POST":
            return PlatformResponse(405, _json_bytes({"error": "method_not_allowed"}))
        run_id, action = orch_action.group(1), orch_action.group(2)
        reason = None
        if body:
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
                if isinstance(payload.get("reason"), str):
                    reason = payload.get("reason")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))

        def _run_scheduler_tick() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
            from issue_fix_bot.platform.assignment_scheduler import scheduler_tick

            executions_out: list[dict[str, Any]] = []
            dispatched_out: list[dict[str, Any]] = []
            try:
                tick_results = scheduler_tick(
                    store,
                    tenant_id=ctx.tenant.id,
                    run_id=run_id,
                    repo_root=root,
                    created_by=ctx.user.id,
                    env=env,
                )
                for d in tick_results:
                    if d.ok and d.execute is not None:
                        executions_out.append(
                            _agent_execution_dict(d.execute.execution)
                        )
                    if d.assignment is not None:
                        dispatched_out.append(
                            {
                                "ok": d.ok,
                                "error": d.error,
                                "assignment": _orchestration_assignment_dict(
                                    d.assignment
                                ),
                            }
                        )
            except ValueError:
                return [], []
            return executions_out, dispatched_out

        if action == "tick":
            run = store.get_orchestration_run(tenant_id=ctx.tenant.id, run_id=run_id)
            if run is None:
                return PlatformResponse(404, _json_bytes({"error": "not_found"}))
            started_executions, dispatched = _run_scheduler_tick()
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="orchestration.tick",
                resource_type="orchestration",
                resource_id=run_id,
                detail={
                    "status": run.status,
                    "started_executions": len(started_executions),
                    "dispatched": len(dispatched),
                },
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "ok": True,
                        "orchestration": _orchestration_dict(run),
                        "executions": started_executions,
                        "dispatched": dispatched,
                    }
                ),
            )

        try:
            run = store.transition_orchestration_run(
                tenant_id=ctx.tenant.id,
                run_id=run_id,
                action=action,
                actor_id=ctx.user.id,
                reason=reason,
            )
        except ValueError as exc:
            code = str(exc) or "transition_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        started_executions: list[dict[str, Any]] = []
        dispatched: list[dict[str, Any]] = []
        if action == "start":
            started_executions, dispatched = _run_scheduler_tick()
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action=f"orchestration.{action}",
            resource_type="orchestration",
            resource_id=run_id,
            detail={
                "status": run.status,
                "started_executions": len(started_executions),
                "dispatched": len(dispatched),
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "orchestration": _orchestration_dict(run),
                    "executions": started_executions,
                    "dispatched": dispatched,
                }
            ),
        )

    orch_match = _ORCH_ID_RE.match(route)
    if orch_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        run_id = orch_match.group(1)
        run = store.get_orchestration_run(tenant_id=ctx.tenant.id, run_id=run_id)
        if run is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            assignments = store.list_orchestration_assignments(
                tenant_id=ctx.tenant.id, run_id=run_id
            )
            events = store.list_orchestration_events(
                tenant_id=ctx.tenant.id, run_id=run_id
            )
            executions = store.list_agent_executions(
                ctx.tenant.id, orchestration_run_id=run_id, limit=100
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "orchestration": _orchestration_dict(run),
                        "assignments": [
                            _orchestration_assignment_dict(a) for a in assignments
                        ],
                        "events": [_orchestration_event_dict(e) for e in events],
                        "executions": [
                            _agent_execution_dict(e) for e in executions
                        ],
                    }
                ),
            )

    asg_action = _ASSIGNMENT_ACTION_RE.match(route)
    if asg_action:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        if method != "POST":
            return PlatformResponse(405, _json_bytes({"error": "method_not_allowed"}))
        assignment_id, asg_act = asg_action.group(1), asg_action.group(2)
        reason = "cancelled"
        if body:
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
                if isinstance(payload.get("reason"), str) and payload.get("reason"):
                    reason = str(payload.get("reason"))
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        if asg_act == "cancel":
            from issue_fix_bot.platform.assignment_scheduler import cancel_assignment

            updated = cancel_assignment(
                store,
                tenant_id=ctx.tenant.id,
                assignment_id=assignment_id,
                actor_user_id=ctx.user.id,
                reason=reason,
            )
            if updated is None:
                return PlatformResponse(404, _json_bytes({"error": "not_found"}))
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "ok": True,
                        "assignment": _orchestration_assignment_dict(updated),
                    }
                ),
            )

    asg_match = _ASSIGNMENT_ID_RE.match(route)
    if asg_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        if method != "GET":
            return PlatformResponse(405, _json_bytes({"error": "method_not_allowed"}))
        assignment_id = asg_match.group(1)
        assignment = store.get_orchestration_assignment(
            tenant_id=ctx.tenant.id, assignment_id=assignment_id
        )
        if assignment is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        return PlatformResponse(
            200,
            _json_bytes({"assignment": _orchestration_assignment_dict(assignment)}),
        )

    if method == "GET" and route == "/api/sandboxes":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        status_raw = (query.get("status") or [""])[0].strip() or None
        execution_id = (query.get("agent_execution_id") or [""])[0].strip() or None
        sandboxes = store.list_sandbox_instances(
            ctx.tenant.id, status=status_raw, agent_execution_id=execution_id
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {"sandboxes": [_sandbox_instance_dict(s) for s in sandboxes]}
            ),
        )

    if method == "POST" and route == "/api/sandboxes/reclaim":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        from issue_fix_bot.platform.execution_control import reclaim_timed_out

        result = reclaim_timed_out(
            store, tenant_id=ctx.tenant.id, repo_root=root
        )
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="sandbox.reclaim",
            resource_type="sandbox",
            resource_id=None,
            detail={
                "count": len(result.get("reclaimed_sandboxes") or []),
                "timed_out_executions": result.get("timed_out_executions") or [],
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(result),
        )

    sandbox_release = _SANDBOX_RELEASE_RE.match(route)
    if method == "POST" and sandbox_release:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        from issue_fix_bot.platform.sandbox_manager import release_sandbox

        released = release_sandbox(
            store,
            tenant_id=ctx.tenant.id,
            sandbox_id=sandbox_release.group(1),
            repo_root=root,
        )
        if released is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="sandbox.release",
            resource_type="sandbox",
            resource_id=released.id,
            detail={"status": released.status},
        )
        return PlatformResponse(
            200,
            _json_bytes({"ok": True, "sandbox": _sandbox_instance_dict(released)}),
        )

    sandbox_match = _SANDBOX_ID_RE.match(route)
    if sandbox_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        sandbox = store.get_sandbox_instance(
            tenant_id=ctx.tenant.id, sandbox_id=sandbox_match.group(1)
        )
        if sandbox is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            return PlatformResponse(
                200, _json_bytes({"sandbox": _sandbox_instance_dict(sandbox)})
            )

    if method == "GET" and route == "/api/integrations":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        orch_id = (query.get("orchestration_run_id") or [""])[0].strip() or None
        status_raw = (query.get("status") or [""])[0].strip() or None
        runs = store.list_integration_runs(
            ctx.tenant.id, orchestration_run_id=orch_id, status=status_raw
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {"integrations": [_integration_run_dict(r) for r in runs]}
            ),
        )


    if method == "GET" and route == "/api/skills":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        from issue_fix_bot.platform.skill_manager import ensure_builtin_skills

        ensure_builtin_skills(store, tenant_id=ctx.tenant.id)
        skills = store.list_skills(ctx.tenant.id)
        return PlatformResponse(
            200, _json_bytes({"skills": [_skill_dict(s) for s in skills]})
        )

    if method == "POST" and route == "/api/skills":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        slug = str(payload.get("slug") or "").strip()
        name = str(payload.get("name") or "").strip()
        content = str(payload.get("content") or "")
        if not slug or not name or not content.strip():
            return PlatformResponse(400, _json_bytes({"error": "invalid_payload"}))
        try:
            skill, version = store.create_skill(
                tenant_id=ctx.tenant.id,
                slug=slug,
                name=name,
                description=payload.get("description")
                if isinstance(payload.get("description"), str)
                else None,
                content=content,
                source="manual",
                publish=bool(payload.get("publish")),
                created_by=ctx.user.id,
            )
        except ValueError as exc:
            return PlatformResponse(400, _json_bytes({"error": str(exc) or "create_failed"}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="skill.create",
            resource_type="skill",
            resource_id=skill.id,
            detail={"slug": skill.slug, "version": version.version_no},
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "skill": _skill_dict(skill),
                    "version": _skill_version_dict(version),
                }
            ),
        )

    skill_action = _SKILL_ACTION_RE.match(route)
    if skill_action and method == "POST":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        skill_id, action = skill_action.group(1), skill_action.group(2)
        skill = store.get_skill(tenant_id=ctx.tenant.id, skill_id=skill_id)
        if skill is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        payload: dict = {}
        if body:
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        try:
            if action == "publish":
                from issue_fix_bot.platform.skill_manager import publish_skill_version

                content = payload.get("content")
                if not isinstance(content, str) or not content.strip():
                    latest = store.latest_skill_version(
                        tenant_id=ctx.tenant.id, skill_id=skill_id
                    )
                    if latest is None:
                        return PlatformResponse(400, _json_bytes({"error": "content_required"}))
                    content = latest.content
                version = publish_skill_version(
                    store,
                    tenant_id=ctx.tenant.id,
                    skill_id=skill_id,
                    content=content,
                    created_by=ctx.user.id,
                )
                record_audit(
                    store,
                    tenant_id=ctx.tenant.id,
                    user_id=ctx.user.id,
                    action="skill.publish",
                    resource_type="skill",
                    resource_id=skill_id,
                    detail={"version": version.version_no},
                )
                return PlatformResponse(
                    200,
                    _json_bytes(
                        {
                            "ok": True,
                            "skill": _skill_dict(skill),
                            "version": _skill_version_dict(version),
                        }
                    ),
                )
            if action in {"enable", "disable"}:
                updated = store.set_skill_enabled(
                    tenant_id=ctx.tenant.id,
                    skill_id=skill_id,
                    enabled=(action == "enable"),
                )
                return PlatformResponse(
                    200, _json_bytes({"ok": True, "skill": _skill_dict(updated)})
                )
            if action == "grant":
                template_id = payload.get("template_id")
                grant = store.grant_skill(
                    tenant_id=ctx.tenant.id,
                    skill_id=skill_id,
                    template_id=template_id if isinstance(template_id, str) else None,
                    created_by=ctx.user.id,
                )
                record_audit(
                    store,
                    tenant_id=ctx.tenant.id,
                    user_id=ctx.user.id,
                    action="skill.grant",
                    resource_type="skill",
                    resource_id=skill_id,
                    detail={"template_id": grant.template_id or None},
                )
                return PlatformResponse(
                    200, _json_bytes({"ok": True, "grant": _skill_grant_dict(grant)})
                )
            if action == "revoke":
                template_id = payload.get("template_id")
                ok = store.revoke_skill_grant(
                    tenant_id=ctx.tenant.id,
                    skill_id=skill_id,
                    template_id=template_id if isinstance(template_id, str) else None,
                )
                return PlatformResponse(
                    200, _json_bytes({"ok": ok})
                )
        except ValueError as exc:
            code = str(exc) or "skill_action_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        return PlatformResponse(400, _json_bytes({"error": "unknown_action"}))

    skill_match = _SKILL_ID_RE.match(route)
    if skill_match and method == "GET":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        skill = store.get_skill(
            tenant_id=ctx.tenant.id, skill_id=skill_match.group(1)
        )
        if skill is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        versions = store.list_skill_versions(
            tenant_id=ctx.tenant.id, skill_id=skill.id
        )
        grants = store.list_skill_grants(tenant_id=ctx.tenant.id, skill_id=skill.id)
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "skill": _skill_dict(skill),
                    "versions": [_skill_version_dict(v) for v in versions],
                    "grants": [_skill_grant_dict(g) for g in grants],
                }
            ),
        )

    tpl_skills = _AGENT_TEMPLATE_SKILLS_RE.match(route)
    if tpl_skills and method == "GET":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        from issue_fix_bot.platform.skill_manager import resolve_skills_for_template

        template = store.get_agent_template(
            tenant_id=ctx.tenant.id, template_id=tpl_skills.group(1)
        )
        if template is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        loaded = resolve_skills_for_template(
            store, tenant_id=ctx.tenant.id, template_id=template.id
        )
        return PlatformResponse(
            200,
            _json_bytes({"skills": [_loaded_skill_dict(item) for item in loaded]}),
        )


    if method == "POST" and route == "/api/workflows/from-orchestration":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        orch_id = str(payload.get("orchestration_run_id") or "").strip()
        if not orch_id:
            return PlatformResponse(
                400, _json_bytes({"error": "orchestration_run_id_required"})
            )
        from issue_fix_bot.platform.workflow_manager import (
            create_workflow_from_orchestration,
        )

        try:
            name = payload.get("name")
            bundle = create_workflow_from_orchestration(
                store,
                tenant_id=ctx.tenant.id,
                orchestration_run_id=orch_id,
                created_by=ctx.user.id,
                name=name if isinstance(name, str) else None,
            )
        except ValueError as exc:
            code = str(exc) or "workflow_create_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="workflow.create",
            resource_type="workflow",
            resource_id=bundle.run.id,
            detail={
                "orchestration_run_id": orch_id,
                "steps": len(bundle.steps),
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "workflow": _workflow_run_dict(bundle.run),
                    "steps": [_workflow_step_dict(s) for s in bundle.steps],
                    "schema": bundle.schema,
                }
            ),
        )

    if method == "GET" and route == "/api/workflows":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        orch_filter = (query.get("orchestration_run_id") or [""])[0].strip() or None
        wf_runs = store.list_workflow_runs(
            ctx.tenant.id, orchestration_run_id=orch_filter
        )
        return PlatformResponse(
            200,
            _json_bytes({"workflows": [_workflow_run_dict(r) for r in wf_runs]}),
        )

    wf_action = _WORKFLOW_ACTION_RE.match(route)
    if wf_action and method == "POST":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        wf_id, wf_act = wf_action.group(1), wf_action.group(2)
        from issue_fix_bot.platform.workflow_manager import (
            advance_workflow_run,
            transition_workflow_run,
        )

        try:
            if wf_act == "advance":
                fail = False
                reason = None
                if body:
                    try:
                        payload = json.loads(body.decode("utf-8") or "{}")
                    except json.JSONDecodeError:
                        return PlatformResponse(
                            400, _json_bytes({"error": "invalid_json"})
                        )
                    fail = bool(payload.get("fail"))
                    if isinstance(payload.get("error"), str):
                        reason = payload.get("error")
                bundle = advance_workflow_run(
                    store,
                    tenant_id=ctx.tenant.id,
                    run_id=wf_id,
                    fail=fail,
                    error=reason,
                )
            else:
                bundle = transition_workflow_run(
                    store,
                    tenant_id=ctx.tenant.id,
                    run_id=wf_id,
                    action=wf_act,
                )
        except ValueError as exc:
            code = str(exc) or "workflow_action_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action=f"workflow.{wf_act}",
            resource_type="workflow",
            resource_id=bundle.run.id,
            detail={"status": bundle.run.status},
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "workflow": _workflow_run_dict(bundle.run),
                    "steps": [_workflow_step_dict(s) for s in bundle.steps],
                }
            ),
        )

    wf_match = _WORKFLOW_ID_RE.match(route)
    if wf_match and method == "GET":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        wf_run = store.get_workflow_run(
            tenant_id=ctx.tenant.id, run_id=wf_match.group(1)
        )
        if wf_run is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        wf_steps = store.list_workflow_steps(
            tenant_id=ctx.tenant.id, run_id=wf_run.id
        )
        wf_version = store.get_workflow_version(
            tenant_id=ctx.tenant.id, version_id=wf_run.version_id
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "workflow": _workflow_run_dict(wf_run),
                    "steps": [_workflow_step_dict(s) for s in wf_steps],
                    "schema": wf_version.schema if wf_version else {},
                }
            ),
        )

    if method == "POST" and route == "/api/integrations":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        orch_id = str(payload.get("orchestration_run_id") or "").strip()
        if not orch_id:
            return PlatformResponse(
                400, _json_bytes({"error": "orchestration_run_id_required"})
            )
        from issue_fix_bot.platform.integration_manager import (
            create_integration_from_orchestration,
        )

        try:
            run = create_integration_from_orchestration(
                store,
                tenant_id=ctx.tenant.id,
                orchestration_run_id=orch_id,
                repository=(
                    payload.get("repository")
                    if isinstance(payload.get("repository"), str)
                    else None
                ),
                created_by=ctx.user.id,
            )
        except ValueError as exc:
            code = str(exc) or "create_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="integration.create",
            resource_type="integration",
            resource_id=run.id,
            detail={"orchestration_run_id": orch_id},
        )
        return PlatformResponse(
            200,
            _json_bytes({"ok": True, "integration": _integration_run_dict(run)}),
        )

    integ_action = _INTEGRATION_ACTION_RE.match(route)
    if integ_action:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        assert ctx.user is not None
        if method != "POST":
            return PlatformResponse(405, _json_bytes({"error": "method_not_allowed"}))
        run_id, action = integ_action.group(1), integ_action.group(2)
        if action == "collect":
            from issue_fix_bot.platform.integration_manager import (
                collect_patches_from_orchestration,
            )

            try:
                collected = collect_patches_from_orchestration(
                    store, tenant_id=ctx.tenant.id, integration_run_id=run_id
                )
            except ValueError as exc:
                code = str(exc) or "collect_failed"
                status_code = 404 if code.endswith("not_found") else 400
                return PlatformResponse(status_code, _json_bytes({"error": code}))
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="integration.collect",
                resource_type="integration",
                resource_id=run_id,
                detail={"created": collected.created, "skipped": collected.skipped},
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "ok": True,
                        "integration": _integration_run_dict(collected.run),
                        "patches": [
                            _integration_patch_dict(p) for p in collected.patches
                        ],
                        "created": collected.created,
                        "skipped": collected.skipped,
                    }
                ),
            )
        if action == "apply":
            from issue_fix_bot.platform.execution_policy import policy_error_http_status
            from issue_fix_bot.platform.integration_manager import (
                apply_integration_patches,
            )

            preview = False
            if body:
                try:
                    payload = json.loads(body.decode("utf-8") or "{}")
                except json.JSONDecodeError:
                    return PlatformResponse(
                        400, _json_bytes({"error": "invalid_json"})
                    )
                if isinstance(payload, dict):
                    preview = bool(payload.get("preview"))
            try:
                applied = apply_integration_patches(
                    store,
                    tenant_id=ctx.tenant.id,
                    integration_run_id=run_id,
                    repo_root=root,
                    actor_user_id=ctx.user.id if ctx.user else None,
                    preview=preview,
                )
            except ValueError as exc:
                code = str(exc) or "apply_failed"
                if code.endswith("not_found"):
                    status_code = 404
                elif code in {
                    "approval_required",
                    "policy_denied",
                    "plan_required",
                    "plan_not_executable",
                    "decision_revoked",
                    "decision_expired",
                    "decision_stale_plan_version",
                    "actor_not_member",
                    "project_mismatch",
                    "repository_mismatch",
                    "repository_project_mismatch",
                    "plan_run_mismatch",
                }:
                    status_code = policy_error_http_status(code)
                elif code == "artifact_gate_rejected":
                    status_code = 400
                else:
                    status_code = 400
                return PlatformResponse(
                    status_code, _json_bytes({"error": code, "applied": False})
                )
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="integration.apply",
                resource_type="integration",
                resource_id=run_id,
                detail={
                    "applied": len(applied.applied),
                    "rejected": len(applied.rejected),
                    "workspace": applied.workspace,
                    "preview": preview,
                },
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "ok": True,
                        "integration": _integration_run_dict(applied.run),
                        "patches": [
                            _integration_patch_dict(p) for p in applied.patches
                        ],
                        "workspace": applied.workspace,
                        "applied": applied.applied,
                        "rejected": applied.rejected,
                    }
                ),
            )
        if action == "quality":
            from issue_fix_bot.platform.quality_manager import (
                run_integration_quality,
            )

            dry_run = False
            command_override = None
            if body:
                try:
                    payload = json.loads(body.decode("utf-8") or "{}")
                except json.JSONDecodeError:
                    return PlatformResponse(
                        400, _json_bytes({"error": "invalid_json"})
                    )
                dry_run = bool(payload.get("dry_run"))
                raw_cmd = payload.get("command")
                if isinstance(raw_cmd, str):
                    command_override = raw_cmd
            try:
                quality = run_integration_quality(
                    store,
                    tenant_id=ctx.tenant.id,
                    integration_run_id=run_id,
                    repo_root=root,
                    created_by=ctx.user.id,
                    dry_run=dry_run,
                    command_override=command_override,
                )
            except ValueError as exc:
                code = str(exc) or "quality_failed"
                status_code = 404 if code.endswith("not_found") else 400
                return PlatformResponse(status_code, _json_bytes({"error": code}))
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="integration.quality",
                resource_type="quality",
                resource_id=quality.run.id,
                detail={
                    "integration_run_id": run_id,
                    "status": quality.run.status,
                    "skipped": quality.skipped,
                },
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "ok": True,
                        "quality": _quality_run_dict(quality.run),
                        "skipped": quality.skipped,
                    }
                ),
            )
        if action == "deliver":
            from issue_fix_bot.platform.execution_policy import policy_error_http_status
            from issue_fix_bot.platform.integration_manager import (
                create_draft_delivery,
            )

            try:
                delivery = create_draft_delivery(
                    store,
                    tenant_id=ctx.tenant.id,
                    integration_run_id=run_id,
                    created_by=ctx.user.id,
                )
            except ValueError as exc:
                code = str(exc) or "deliver_failed"
                if code.endswith("not_found"):
                    status_code = 404
                elif code == "patch_artifact_required":
                    status_code = 409
                elif code in {
                    "approval_required",
                    "policy_denied",
                    "plan_required",
                    "plan_not_executable",
                    "decision_revoked",
                    "decision_expired",
                    "decision_stale_plan_version",
                    "actor_not_member",
                    "project_mismatch",
                    "repository_mismatch",
                    "repository_project_mismatch",
                    "plan_run_mismatch",
                }:
                    status_code = policy_error_http_status(code)
                else:
                    status_code = 400
                return PlatformResponse(status_code, _json_bytes({"error": code}))
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="integration.deliver",
                resource_type="delivery",
                resource_id=delivery.id,
                detail={"integration_run_id": run_id, "status": delivery.status},
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "ok": True,
                        "delivery": _delivery_record_dict(delivery),
                    }
                ),
            )
        reason = None
        summary = None
        if body:
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
                if isinstance(payload.get("reason"), str):
                    reason = payload.get("reason")
                if isinstance(payload.get("result_summary"), str):
                    summary = payload.get("result_summary")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        try:
            run = store.transition_integration_run(
                tenant_id=ctx.tenant.id,
                run_id=run_id,
                action=action,
                result_summary=summary,
                error=reason,
            )
        except ValueError as exc:
            code = str(exc) or "transition_failed"
            status_code = 404 if code.endswith("not_found") else 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action=f"integration.{action}",
            resource_type="integration",
            resource_id=run_id,
            detail={"status": run.status},
        )
        return PlatformResponse(
            200,
            _json_bytes({"ok": True, "integration": _integration_run_dict(run)}),
        )

    integ_match = _INTEGRATION_ID_RE.match(route)
    if integ_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        run_id = integ_match.group(1)
        run = store.get_integration_run(tenant_id=ctx.tenant.id, run_id=run_id)
        if run is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            patches = store.list_integration_patches(
                tenant_id=ctx.tenant.id, integration_run_id=run_id
            )
            deliveries = store.list_delivery_records(
                ctx.tenant.id, integration_run_id=run_id
            )
            qualities = store.list_quality_runs(
                ctx.tenant.id, integration_run_id=run_id
            )
            return PlatformResponse(
                200,
                _json_bytes(
                    {
                        "integration": _integration_run_dict(run),
                        "patches": [_integration_patch_dict(p) for p in patches],
                        "deliveries": [
                            _delivery_record_dict(d) for d in deliveries
                        ],
                        "qualities": [_quality_run_dict(q) for q in qualities],
                    }
                ),
            )

    if method == "GET" and route == "/api/deliveries":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        integ_id = (query.get("integration_run_id") or [""])[0].strip() or None
        deliveries = store.list_delivery_records(
            ctx.tenant.id, integration_run_id=integ_id
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {"deliveries": [_delivery_record_dict(d) for d in deliveries]}
            ),
        )

    publish_match = _DELIVERY_PUBLISH_RE.match(route)
    if publish_match and method == "POST":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        dry_run = False
        if body:
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
            dry_run = bool(payload.get("dry_run"))
        from issue_fix_bot.platform.delivery_publisher import publish_delivery

        from issue_fix_bot.platform.execution_policy import policy_error_http_status

        try:
            published = publish_delivery(
                store,
                tenant_id=ctx.tenant.id,
                delivery_id=publish_match.group(1),
                repo_root=root,
                dry_run=dry_run,
                env=env,
                actor_user_id=ctx.user.id if ctx.user else None,
            )
        except ValueError as exc:
            code = str(exc) or "publish_failed"
            if code.endswith("not_found"):
                status_code = 404
            elif code in {
                "patch_artifact_required",
                "quality_required",
                "quality_not_passed",
                "quality_skipped",
                "delivery_not_publishable",
            }:
                status_code = 409
            elif code in {
                "approval_required",
                "policy_denied",
                "plan_required",
                "plan_not_executable",
                "decision_revoked",
                "actor_not_member",
                "project_mismatch",
                "repository_mismatch",
                "repository_project_mismatch",
                "plan_run_mismatch",
            }:
                status_code = policy_error_http_status(code)
            else:
                status_code = 400
            return PlatformResponse(status_code, _json_bytes({"error": code}))
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="delivery.publish",
            resource_type="delivery",
            resource_id=published.delivery.id,
            detail={
                "status": published.delivery.status,
                "dry_run": published.dry_run,
                "pull_request_url": published.pull_request_url,
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "delivery": _delivery_record_dict(published.delivery),
                    "pull_request_url": published.pull_request_url,
                    "dry_run": published.dry_run,
                    "changed_files": published.changed_files,
                }
            ),
        )

    delivery_match = _DELIVERY_ID_RE.match(route)
    if delivery_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        delivery = store.get_delivery_record(
            tenant_id=ctx.tenant.id, delivery_id=delivery_match.group(1)
        )
        if delivery is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if method == "GET":
            return PlatformResponse(
                200, _json_bytes({"delivery": _delivery_record_dict(delivery)})
            )

    if method == "GET" and route == "/api/repositories":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "repositories": _repositories_with_stats(
                        store, tenant_id=ctx.tenant.id
                    )
                }
            ),
        )

    if method == "POST" and route == "/api/repositories/bind":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        full_name = str(payload.get("full_name") or "").strip()
        installation_id = payload.get("installation_id")
        if not full_name or "/" not in full_name or not isinstance(installation_id, int):
            return PlatformResponse(400, _json_bytes({"error": "invalid_payload"}))
        # tenant must own installation
        owned = {
            item.installation_id for item in store.list_installations(ctx.tenant.id)
        }
        if installation_id not in owned:
            return PlatformResponse(403, _json_bytes({"error": "installation_forbidden"}))
        project_id = payload.get("project_id")
        if project_id is not None and not isinstance(project_id, int):
            return PlatformResponse(400, _json_bytes({"error": "invalid_project_id"}))
        try:
            repo = store.bind_repository(
                tenant_id=ctx.tenant.id,
                installation_id=installation_id,
                full_name=full_name,
                private=bool(payload.get("private")),
                default_branch=payload.get("default_branch"),
                enabled=bool(payload.get("enabled", True)),
                project_id=project_id,
            )
        except ValueError as exc:
            if str(exc) == "project_not_found":
                return PlatformResponse(404, _json_bytes({"error": "project_not_found"}))
            raise
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="repository.bind",
            resource_type="repository",
            resource_id=full_name,
            detail={
                "installation_id": installation_id,
                "enabled": repo.enabled,
                "project_id": repo.project_id,
            },
        )
        return PlatformResponse(200, _json_bytes({"ok": True, "repository": _repo_dict(repo)}))

    if method == "POST" and route == "/api/repositories/unbind":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        full_name = str(payload.get("full_name") or "").strip()
        ok = store.unbind_repository(tenant_id=ctx.tenant.id, full_name=full_name)
        if ok:
            assert ctx.user is not None
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="repository.unbind",
                resource_type="repository",
                resource_id=full_name,
            )
        return PlatformResponse(200, _json_bytes({"ok": ok}))

    if method == "POST" and route == "/api/repositories/enable":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        full_name = str(payload.get("full_name") or "").strip()
        enabled = bool(payload.get("enabled", True))
        repo = store.set_repository_enabled(
            tenant_id=ctx.tenant.id, full_name=full_name, enabled=enabled
        )
        if repo is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="repository.enable" if enabled else "repository.disable",
            resource_type="repository",
            resource_id=full_name,
            detail={"enabled": enabled},
        )
        return PlatformResponse(200, _json_bytes({"ok": True, "repository": asdict(repo)}))

    # --- audit logs ---
    if method == "GET" and route == "/api/audit-logs":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        action = (query.get("action") or [None])[0]
        resource_type = (query.get("resource_type") or [None])[0]
        resource_id = (query.get("resource_id") or [None])[0]
        correlation = (query.get("correlation_id") or [None])[0]
        q = (query.get("q") or [None])[0]
        limit_raw = (query.get("limit") or ["100"])[0]
        try:
            limit = int(limit_raw)
        except ValueError:
            limit = 100
        rows = store.list_audit_logs(
            tenant_id=ctx.tenant.id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            correlation_id=correlation,
            q=q,
            limit=limit,
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "logs": [audit_to_dict(r) for r in rows],
                    "correlation_id": get_correlation_id(),
                }
            ),
        )

    trace_match = _TRACE_ID_RE.match(route)
    if method == "GET" and trace_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        corr = trace_match.group(1)
        rows = store.list_audit_logs(
            tenant_id=ctx.tenant.id, correlation_id=corr, limit=200
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "correlation_id": corr,
                    "logs": [audit_to_dict(r) for r in rows],
                    "count": len(rows),
                }
            ),
        )

    # --- overview (dashboard / costs / monitoring) ---
    if method == "GET" and route == "/api/runtimes":
        denied = require_user(ctx)
        if denied:
            return denied
        from issue_fix_bot.backends import detect_runtimes

        runtimes = detect_runtimes()
        return PlatformResponse(
            200,
            _json_bytes({"runtimes": [item.to_dict() for item in runtimes]}),
        )

    if method == "GET" and route == "/api/console/bootstrap":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        task_limit_raw = (query.get("task_limit") or ["100"])[0]
        try:
            task_limit = max(1, min(int(task_limit_raw), 500))
        except ValueError:
            task_limit = 100
        tasks = store.list_tasks(tenant_id=ctx.tenant.id, limit=task_limit)
        overview = build_overview(store, tenant_id=ctx.tenant.id, repo_root=root)
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "generated_at": overview.get("generated_at"),
                    "overview": overview,
                    "tasks": _tasks_with_recovery(store, tasks, repo_root=root),
                    "repositories": _repositories_with_stats(
                        store, tenant_id=ctx.tenant.id
                    ),
                    "model_settings": _model_settings_payload(
                        store, tenant_id=ctx.tenant.id, settings=settings
                    ),
                }
            ),
        )

    if method == "GET" and route == "/api/overview":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        payload = build_overview(
            store, tenant_id=ctx.tenant.id, repo_root=root
        )
        return PlatformResponse(200, _json_bytes(payload))

    if method == "GET" and route == "/api/costs":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        from issue_fix_bot.platform.cost_manager import build_cost_report

        report = build_cost_report(store, tenant_id=ctx.tenant.id, limit=50)
        return PlatformResponse(200, _json_bytes(report))

    if method == "GET" and route == "/api/costs/usage":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        from issue_fix_bot.platform.cost_manager import usage_to_dict

        limit_raw = (query.get("limit") or ["50"])[0]
        try:
            limit = int(limit_raw)
        except ValueError:
            limit = 50
        rows = store.list_usage_records(tenant_id=ctx.tenant.id, limit=limit)
        return PlatformResponse(
            200, _json_bytes({"usage": [usage_to_dict(r) for r in rows]})
        )

    # --- settings / model ---
    if method == "GET" and route == "/api/settings/model":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        row = store.get_provider_config(ctx.tenant.id)
        return PlatformResponse(
            200,
            _json_bytes(provider_public_dict(row, config_secret=settings.config_secret)),
        )

    if method == "PUT" and route == "/api/settings/model":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            return PlatformResponse(400, _json_bytes({"error": "invalid_json"}))
        if not isinstance(payload, dict):
            return PlatformResponse(400, _json_bytes({"error": "invalid_payload"}))
        try:
            row = upsert_from_payload(
                store,
                tenant_id=ctx.tenant.id,
                payload=payload,
                config_secret=settings.config_secret,
            )
        except (TypeError, ValueError) as exc:
            return PlatformResponse(
                400, _json_bytes({"error": "invalid_payload", "detail": str(exc)})
            )
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="settings.model.update",
            resource_type="provider_config",
            resource_id=str(ctx.tenant.id),
            detail={
                "provider": row.provider,
                "model": row.model,
                "api_key_updated": bool(payload.get("api_key")),
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "settings": provider_public_dict(
                        row, config_secret=settings.config_secret
                    ),
                }
            ),
        )

    # --- tasks ---
    if method == "GET" and route == "/api/tasks":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        status = (query.get("status") or [None])[0]
        q = (query.get("q") or [None])[0]
        limit_raw = (query.get("limit") or ["100"])[0]
        try:
            limit = int(limit_raw)
        except ValueError:
            limit = 100
        tasks = store.list_tasks(
            tenant_id=ctx.tenant.id, status=status, q=q, limit=limit
        )
        return PlatformResponse(
            200,
            _json_bytes({"tasks": _tasks_with_recovery(store, tasks, repo_root=root)}),
        )

    artifact_match = _TASK_ARTIFACT_RE.match(route)
    if method == "GET" and artifact_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        task_id, kind = artifact_match.group(1), artifact_match.group(2)
        task = store.get_task(tenant_id=ctx.tenant.id, task_id=task_id)
        if task is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        art = store.get_task_artifact(task_id=task_id, kind=kind)
        if art is None:
            return PlatformResponse(404, _json_bytes({"error": "artifact_not_found"}))
        raw = read_artifact_bytes(store, art, repo_root=root)
        if raw is None:
            return PlatformResponse(404, _json_bytes({"error": "artifact_missing_file"}))
        return PlatformResponse(200, raw, content_type=art.content_type)

    detail_match = _TASK_ID_RE.match(route)
    if method == "GET" and detail_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        task_id = detail_match.group(1)
        task = store.get_task(tenant_id=ctx.tenant.id, task_id=task_id)
        if task is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        attempts = store.list_task_attempts(task_id)
        artifacts = store.list_task_artifacts(task_id)
        summary = summarize_from_artifacts(store, task_id=task_id, repo_root=root)
        from issue_fix_bot.platform.recovery import describe_task_recovery
        from issue_fix_bot.queue import create_job_queue, load_queue_settings

        queue = create_job_queue(load_queue_settings(repo_root=root))
        task_payload = task_to_dict(task)
        recovery = describe_task_recovery(task, queue)
        task_payload["recovery"] = recovery
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "task": task_payload,
                    "recovery": recovery,
                    "attempts": [
                        {
                            "id": a.id,
                            "attempt_no": a.attempt_no,
                            "status": a.status,
                            "error": a.error,
                            "created_at": a.created_at,
                            "finished_at": a.finished_at,
                        }
                        for a in attempts
                    ],
                    "artifacts": [
                        {
                            "kind": a.kind,
                            "attempt_id": a.attempt_id,
                            "content_type": a.content_type,
                            "bytes": a.bytes,
                            "created_at": a.created_at,
                        }
                        for a in artifacts
                    ],
                    "summary": summary,
                }
            ),
        )

    if method == "POST" and route == _TASKS_RECOVER_STALE:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        action = str(payload.get("action") or "release").strip().lower()
        if action not in {"release", "requeue"}:
            return PlatformResponse(400, _json_bytes({"error": "invalid_action"}))
        from issue_fix_bot.platform.recovery import recover_stale_tasks

        result = recover_stale_tasks(
            store,
            tenant_id=ctx.tenant.id,
            repo_root=root,
            action=action,  # type: ignore[arg-type]
        )
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="task.recover_stale",
            resource_type="task",
            resource_id="*",
            detail={
                "action": action,
                "recovered_count": result.get("recovered_count"),
                "reclaimed_jobs": result.get("reclaimed_jobs"),
            },
        )
        return PlatformResponse(200, _json_bytes(result))

    recover_match = _TASK_RECOVER_RE.match(route)
    if method == "POST" and recover_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        task_id = recover_match.group(1)
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        action = str(payload.get("action") or "release").strip().lower()
        if action not in {"release", "requeue"}:
            return PlatformResponse(400, _json_bytes({"error": "invalid_action"}))
        from issue_fix_bot.platform.recovery import recover_task

        result = recover_task(
            store,
            tenant_id=ctx.tenant.id,
            task_id=task_id,
            repo_root=root,
            action=action,  # type: ignore[arg-type]
        )
        if not result.get("ok"):
            from issue_fix_bot.platform.execution_policy import policy_error_http_status

            err = str(result.get("error") or "")
            if err == "not_found":
                code = 404
            elif err == "not_recoverable":
                code = 409
            elif result.get("enqueued") is False or result.get("requeue_error"):
                code = policy_error_http_status(err)
            else:
                code = 409
            return PlatformResponse(code, _json_bytes(result))
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="task.recover",
            resource_type="task",
            resource_id=task_id,
            detail={
                "action": result.get("action"),
                "new_task_id": (result.get("new_task") or {}).get("id"),
            },
        )
        return PlatformResponse(200, _json_bytes(result))

    cancel_match = _TASK_CANCEL_RE.match(route)
    if method == "POST" and cancel_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        task_id = cancel_match.group(1)
        task = store.get_task(tenant_id=ctx.tenant.id, task_id=task_id)
        if task is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        from issue_fix_bot.platform.recovery import describe_task_recovery
        from issue_fix_bot.queue import create_job_queue, load_queue_settings

        settings_q = load_queue_settings(repo_root=root)
        queue = create_job_queue(settings_q)
        recovery = describe_task_recovery(task, queue)
        if task.status != "pending" and not (
            task.status == "running" and recovery.get("recoverable")
        ):
            return PlatformResponse(
                409, _json_bytes({"error": "not_cancellable", "status": task.status})
            )
        job = queue.load(task.queue_job_id)
        if job is not None and job.status in {"pending", "running"}:
            job.status = "dead"
            job.reason = "cancelled from console"
            job.last_error = "cancelled"
            job.next_attempt_at = None
            from issue_fix_bot.queue import clear_lease

            clear_lease(job)
            queue.save(job)
        updated = store.update_task_status(
            task_id=task_id,
            status="cancelled",
            last_error="cancelled",
            reason="cancelled from console",
        )
        from issue_fix_bot.platform.execution_control import cancel_task_resources

        resources = cancel_task_resources(
            store,
            tenant_id=ctx.tenant.id,
            task_id=task_id,
            repo_root=root,
            reason="cancelled from console",
        )
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="task.cancel",
            resource_type="task",
            resource_id=task_id,
            detail={
                "repository": task.repository,
                "released_sandboxes": resources.get("released_sandboxes"),
                "cancelled_executions": resources.get("cancelled_executions"),
            },
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "task": task_to_dict(updated) if updated else None,
                    "resources": resources,
                }
            ),
        )

    sync_match = _TASK_SYNC_RE.match(route)
    if method == "POST" and sync_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        task_id = sync_match.group(1)
        from issue_fix_bot.platform.gha_sync import sync_task_artifacts_from_gha

        result = sync_task_artifacts_from_gha(
            store,
            task_id=task_id,
            tenant_id=ctx.tenant.id,
            repo_root=root,
            token_env=env,
        )
        if result.ok:
            assert ctx.user is not None
            record_audit(
                store,
                tenant_id=ctx.tenant.id,
                user_id=ctx.user.id,
                action="task.sync_artifacts",
                resource_type="task",
                resource_id=task_id,
                detail={
                    "run_id": result.run_id,
                    "matched_by": result.matched_by,
                },
            )
        if not result.ok:
            code = 404 if result.error in {"not_found", "run_not_found", "artifact_not_found"} else 409
            if result.error and result.error.startswith("token_failed"):
                code = 502
            if result.error and result.error.startswith("download_failed"):
                code = 502
            return PlatformResponse(
                code,
                _json_bytes(
                    {
                        "error": result.error or "sync_failed",
                        "run_id": result.run_id,
                        "run_url": result.run_url,
                        "matched_by": result.matched_by,
                    }
                ),
            )
        attempts = store.list_task_attempts(task_id)
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "task": result.task,
                    "attempts": [
                        {
                            "id": a.id,
                            "attempt_no": a.attempt_no,
                            "status": a.status,
                            "error": a.error,
                            "created_at": a.created_at,
                            "finished_at": a.finished_at,
                        }
                        for a in attempts
                    ],
                    "artifacts": result.artifacts or [],
                    "summary": result.summary,
                    "run_url": result.run_url,
                    "run_id": result.run_id,
                    "matched_by": result.matched_by,
                }
            ),
        )

    retry_match = _TASK_RETRY_RE.match(route)
    if method == "POST" and retry_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        task_id = retry_match.group(1)
        task = store.get_task(tenant_id=ctx.tenant.id, task_id=task_id)
        if task is None:
            return PlatformResponse(404, _json_bytes({"error": "not_found"}))
        if task.status not in {"failed", "dead"}:
            return PlatformResponse(
                409, _json_bytes({"error": "not_retryable", "status": task.status})
            )
        payload = parse_client_payload(task)
        if not payload:
            return PlatformResponse(400, _json_bytes({"error": "missing_payload"}))
        from issue_fix_bot.platform.execution_policy import (
            ExecutionPolicyDenied,
            authorize_platform_job_payload,
            is_platform_agent_payload,
            policy_error_http_status,
        )
        from issue_fix_bot.platform.tasks import stamp_platform_task_id, upsert_task_from_queue_job
        from issue_fix_bot.queue import create_job_queue, load_queue_settings

        if is_platform_agent_payload(payload):
            # Ensure tenant stamp for later worker claim-time re-auth.
            if payload.get("tenant_id") is None:
                payload = {**payload, "tenant_id": ctx.tenant.id}
            try:
                authorize_platform_job_payload(
                    store,
                    tenant_id=ctx.tenant.id,
                    payload=payload,
                    source="http",
                    actor_user_id=ctx.user.id if ctx.user else None,
                    audit=True,
                )
            except ExecutionPolicyDenied as exc:
                code = exc.verdict.error_code or "policy_denied"
                return PlatformResponse(
                    policy_error_http_status(code),
                    _json_bytes({"error": code, "enqueued": False}),
                )

        settings_q = load_queue_settings(repo_root=root)
        queue = create_job_queue(settings_q)
        # Drop delivery_id so enqueue creates a fresh job (avoid idempotent reuse).
        new_job = queue.enqueue(
            repository=task.repository,
            client_payload=payload,
            delivery_id=None,
            reason=f"retry of {task.id}",
        )
        stamped = stamp_platform_task_id(new_job)
        queue.save(stamped)
        new_task = upsert_task_from_queue_job(
            store, stamped, tenant_id=ctx.tenant.id
        )
        store.create_task_attempt(
            task_id=stamped.id,
            attempt_no=1,
            status="queued",
            error=f"retry of {task.id}",
            finished=False,
        )
        assert ctx.user is not None
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="task.retry",
            resource_type="task",
            resource_id=task_id,
            detail={"new_task_id": stamped.id, "repository": task.repository},
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": True,
                    "task": task_to_dict(new_task) if new_task else None,
                    "retried_from": task.id,
                }
            ),
        )

    if route.startswith("/api/tasks"):
        return PlatformResponse(404, _json_bytes({"error": "not_found"}))

    return None
