"""EXE-022/024: run platform jobs inside independent sandbox workspaces + collect artifacts."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from issue_fix_bot.backends import API_BACKEND_ID, resolve_backend_id
from issue_fix_bot.fleet import load_effective_bot_config
from issue_fix_bot.model_routing import resolve_model_candidates
from issue_fix_bot.models import AgentResult, CostInfo, RunContext, TestResult
from issue_fix_bot.patch import generate_patch
from issue_fix_bot.platform.artifacts import index_run_artifacts
from issue_fix_bot.platform.bindings import open_platform_store
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import QueueJob
from issue_fix_bot.sandbox import sandbox_hardening_report


@dataclass(frozen=True)
class LocalSandboxRunResult:
    ok: bool
    reason: str
    artifact_dir: str | None = None
    execution_id: str | None = None
    sandbox_id: str | None = None
    patch_file: str | None = None
    changed_files: list[str] | None = None


def is_local_sandbox_job(payload: dict[str, Any] | None) -> bool:
    if not isinstance(payload, dict):
        return False
    if payload.get("force_github_dispatch") is True:
        return False
    workspace = str(payload.get("sandbox_workspace") or "").strip()
    if not workspace:
        return False
    source = str(payload.get("source") or "")
    return source == "platform_runtime_adapter" or bool(payload.get("sandbox_id"))


def _should_collect_only(
    payload: dict[str, Any],
    env: dict[str, str] | None,
    *,
    backend_id: str = API_BACKEND_ID,
) -> bool:
    if payload.get("collect_only") is True:
        return True
    source = env if env is not None else os.environ
    flag = (source.get("ISSUE_FIX_BOT_SANDBOX_COLLECT_ONLY") or "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return True
    # Local CLI backends use their own login state and do not need provider keys.
    if (backend_id or API_BACKEND_ID).strip().lower() != API_BACKEND_ID:
        return False
    # Without model credentials, still prove workspace isolation + artifact collection.
    return not any(
        source.get(key)
        for key in (
            "OPENAI_API_KEY",
            "DEEPSEEK_API_KEY",
            "ANTHROPIC_API_KEY",
            "LITELLM_API_KEY",
        )
    )


def build_platform_run_context(
    *,
    payload: dict[str, Any],
    repo_root: Path,
    workspace: Path,
    fleet_path: Path | None = None,
) -> RunContext:
    repository = ""
    repo_block = payload.get("repository")
    if isinstance(repo_block, dict):
        repository = str(repo_block.get("full_name") or "").strip()
    if not repository:
        repository = str(payload.get("repository_full_name") or "").strip()
    if not repository:
        raise ValueError("repository_required")

    issue = payload.get("issue") if isinstance(payload.get("issue"), dict) else {}
    mode = str(payload.get("mode") or "fix").strip().lower()
    if mode not in {"fix", "explain", "review", "ci_fix"}:
        mode = "fix"

    effective = load_effective_bot_config(
        repo_root, repository=repository, fleet_path=fleet_path
    )
    config = effective.config.model_copy(update={"sandbox": "local"})
    updates: dict[str, Any] = {}
    if isinstance(payload.get("fallback_models"), list):
        updates["fallback_models"] = [
            str(x).strip() for x in payload["fallback_models"] if str(x).strip()
        ]
    for key in ("cost_limit", "daily_cost_limit", "max_steps", "timeout_seconds"):
        if payload.get(key) is not None:
            updates[key] = payload[key]
    backend_override = payload.get("agent_backend")
    if isinstance(backend_override, str) and backend_override.strip():
        updates["agent_backend"] = backend_override.strip().lower()
    if updates:
        config = config.model_copy(update=updates)

    model_override = payload.get("model")
    if not isinstance(model_override, str) or not model_override.strip():
        model_override = None
    else:
        model_override = model_override.strip()
    candidates = resolve_model_candidates(config, mode, override=model_override)

    base_commit = str(payload.get("sandbox_base_commit") or "").strip()
    if not base_commit:
        try:
            import subprocess

            completed = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(workspace),
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode == 0:
                base_commit = completed.stdout.strip()
        except OSError:
            base_commit = ""

    title = str(issue.get("title") or payload.get("role") or "platform agent task")
    body = str(issue.get("body") or title)
    if isinstance(payload.get("prompt_override"), str) and payload["prompt_override"].strip():
        body = f"{body}\n\nAgent prompt:\n{payload['prompt_override']}".strip()

    return RunContext(
        repository=repository,
        issue_number=int(issue.get("number") or 0),
        issue_title=title,
        issue_body=body,
        issue_comments=[],
        base_branch="main",
        base_sha=base_commit or "0" * 40,
        triggered_by="platform",
        trigger_comment_id=0,
        model_name=candidates[0],
        model_candidates=candidates,
        mode=mode,  # type: ignore[arg-type]
        config=config,
    )


def _write_collect_only_artifacts(
    *,
    context: RunContext,
    workspace: Path,
    artifact_dir: Path,
    payload: dict[str, Any],
) -> AgentResult:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    patch_path = artifact_dir / "changes.patch"
    changed: list[str] = []
    # Keep outside forbidden `.issue-fix-bot/**` so generate_patch can capture it.
    marker = workspace / "SANDBOX_RUN.md"
    marker.write_text(
        "# Sandbox collect-only run\n\n"
        f"- execution: `{payload.get('agent_execution_id')}`\n"
        f"- sandbox: `{payload.get('sandbox_id')}`\n"
        f"- task: `{payload.get('platform_task_id')}`\n",
        encoding="utf-8",
    )
    try:
        changed = generate_patch(workspace, patch_path, context.config)
    except Exception as exc:  # noqa: BLE001
        result = AgentResult(
            status="failed",
            exit_status="CollectFailed",
            submission="",
            changed_files=[],
            patch_file=None,
            test=TestResult(status="not_run"),
            cost=CostInfo(
                cost_usd=0.0,
                cost_limit=context.config.cost_limit,
                daily_cost_limit=context.config.daily_cost_limit,
                api_calls=0,
                model_name=context.model_name,
                attempted_models=[context.model_name],
                mode=context.mode,
            ),
            sandbox="local",
            model_name=context.model_name,
            attempted_models=[context.model_name],
            error=f"{type(exc).__name__}: {exc}",
        )
        (artifact_dir / "agent-result.json").write_text(
            result.model_dump_json(indent=2), encoding="utf-8"
        )
        return result

    result = AgentResult(
        status="success",
        exit_status="Collected",
        submission="collect-only sandbox run",
        changed_files=changed,
        patch_file=patch_path.name if patch_path.exists() else None,
        test=TestResult(status="not_run"),
        cost=CostInfo(
            cost_usd=0.0,
            cost_limit=context.config.cost_limit,
            daily_cost_limit=context.config.daily_cost_limit,
            api_calls=0,
            model_name=context.model_name,
            attempted_models=[context.model_name],
            mode=context.mode,
        ),
        sandbox="local",
        model_name=context.model_name,
        attempted_models=[context.model_name],
        error=None,
    )
    (artifact_dir / "agent-result.json").write_text(
        result.model_dump_json(indent=2), encoding="utf-8"
    )
    (artifact_dir / "cost-report.json").write_text(
        result.cost.model_dump_json(indent=2) if result.cost else "{}",
        encoding="utf-8",
    )
    (artifact_dir / "agent-log.json").write_text(
        json.dumps({"mode": "collect_only", "messages": []}, indent=2),
        encoding="utf-8",
    )
    (artifact_dir / "model-report.json").write_text(
        json.dumps(
            {
                "selected": context.model_name,
                "candidates": context.model_candidates,
                "attempted": [context.model_name],
                "failover_notes": ["collect_only"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return result


def _enrich_sandbox_report(
    artifact_dir: Path,
    *,
    payload: dict[str, Any],
    workspace: Path,
    context: RunContext,
) -> None:
    report_path = artifact_dir / "sandbox-report.json"
    report: dict[str, Any] = {}
    if report_path.is_file():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            report = {}
    if not report:
        report = sandbox_hardening_report(context.config, mode="local")
    report.update(
        {
            "sandbox_id": payload.get("sandbox_id"),
            "agent_execution_id": payload.get("agent_execution_id"),
            "workspace_path": str(workspace),
            "base_commit": payload.get("sandbox_base_commit"),
            "independent_workspace": True,
            "execution_path": "local_sandbox",
        }
    )
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def run_local_sandbox_job(
    job: QueueJob,
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    store: PlatformStore | None = None,
    env: dict[str, str] | None = None,
) -> LocalSandboxRunResult:
    payload = dict(job.client_payload or {})
    workspace_raw = str(payload.get("sandbox_workspace") or "").strip()
    if not workspace_raw:
        return LocalSandboxRunResult(ok=False, reason="sandbox_workspace_missing")
    workspace = Path(workspace_raw)
    if not workspace.is_dir():
        return LocalSandboxRunResult(ok=False, reason="sandbox_workspace_missing_dir")

    platform_store = store or open_platform_store(repo_root, env=env)
    if platform_store is None:
        return LocalSandboxRunResult(ok=False, reason="platform_store_unavailable")

    task = platform_store.get_task_by_id(job.id)
    tenant_id = task.tenant_id if task is not None else None
    if tenant_id is None:
        # Fall back to primary tenant of first user — should not happen for adapter jobs.
        return LocalSandboxRunResult(ok=False, reason="tenant_not_found")

    sandbox_id = str(payload.get("sandbox_id") or "").strip() or None
    execution_id = str(payload.get("agent_execution_id") or "").strip() or None
    artifact_dir = workspace.parent / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    if sandbox_id:
        platform_store.update_sandbox_instance_status(
            tenant_id=tenant_id, sandbox_id=sandbox_id, status="RUNNING"
        )
    if execution_id:
        platform_store.update_agent_execution_status(
            tenant_id=tenant_id, execution_id=execution_id, status="RUNNING"
        )
    # B4: QUEUED → RUNNING on worker claim/start
    assignment_id = str(payload.get("assignment_id") or "").strip() or None
    if assignment_id:
        from issue_fix_bot.platform.assignment_scheduler import (
            mark_assignment_started_on_claim,
        )

        mark_assignment_started_on_claim(
            platform_store,
            tenant_id=tenant_id,
            assignment_id=assignment_id,
        )

    try:
        context = build_platform_run_context(
            payload=payload,
            repo_root=repo_root,
            workspace=workspace,
            fleet_path=fleet_path,
        )
        # Expose task id for artifact indexing helpers.
        os.environ["ISSUE_FIX_BOT_TASK_ID"] = job.id

        backend_id = resolve_backend_id(context.config, env=env)
        if _should_collect_only(payload, env, backend_id=backend_id):
            result = _write_collect_only_artifacts(
                context=context,
                workspace=workspace,
                artifact_dir=artifact_dir,
                payload=payload,
            )
        else:
            from issue_fix_bot.agent_runner import run_agent

            result = run_agent(context, workspace, artifact_dir)

        _enrich_sandbox_report(
            artifact_dir, payload=payload, workspace=workspace, context=context
        )

        # EXE-026: validate patch/commit artifacts before indexing as success.
        if result.status == "success" and context.mode not in {"explain", "review"}:
            from issue_fix_bot.artifact_validate import (
                resolve_validation_base_commit,
                validate_execution_artifacts,
            )

            base = str(
                payload.get("sandbox_base_commit") or context.base_sha or ""
            ).strip()
            validation = validate_execution_artifacts(
                repo_dir=workspace,
                artifact_dir=artifact_dir,
                config=context.config,
                base_commit=resolve_validation_base_commit(workspace, base or None),
                expected_paths=list(result.changed_files or []) or None,
                require_patch=True,
            )
            if not validation.ok:
                result = result.model_copy(
                    update={
                        "status": "failed",
                        "error": f"ArtifactValidationError: {validation.error}",
                        "exit_status": "ArtifactInvalid",
                    }
                )

        if sandbox_id:
            platform_store.update_sandbox_instance_status(
                tenant_id=tenant_id, sandbox_id=sandbox_id, status="COLLECTING"
            )

        attempt = index_run_artifacts(
            platform_store,
            task_id=job.id,
            artifact_dir=artifact_dir,
            tenant_id=tenant_id,
            repo_root=repo_root,
            status="indexed" if result.status == "success" else "failed",
        )
        # Explicit ledger write for collect-only / agent runs (idempotent with artifacts hook).
        try:
            from issue_fix_bot.platform.cost_manager import record_usage

            if result.cost is not None:
                record_usage(
                    platform_store,
                    tenant_id=tenant_id,
                    cost_usd=float(result.cost.cost_usd or 0),
                    api_calls=result.cost.api_calls,
                    model_name=result.model_name or result.cost.model_name,
                    mode=context.mode,
                    repository=context.repository,
                    task_id=job.id,
                    attempt_id=attempt.id if attempt else None,
                    agent_execution_id=execution_id,
                    agent_instance_id=str(payload.get("agent_instance_id") or "")
                    or None,
                    correlation_id=str(payload.get("correlation_id") or "") or None,
                    source="artifact",
                    detail={"exit_status": result.exit_status},
                )
        except Exception as exc:  # noqa: BLE001
            print(f"warning: usage record failed: {type(exc).__name__}: {exc}")

        # Persist artifact pointers onto sandbox hardening for UI.
        if sandbox_id:
            sbx = platform_store.get_sandbox_instance(
                tenant_id=tenant_id, sandbox_id=sandbox_id
            )
            hardening = dict(sbx.hardening) if sbx and isinstance(sbx.hardening, dict) else {}
            hardening["artifact_dir"] = str(artifact_dir)
            hardening["changed_files"] = list(result.changed_files or [])
            hardening["patch_file"] = result.patch_file
            platform_store.update_sandbox_instance(
                tenant_id=tenant_id,
                sandbox_id=sandbox_id,
                status="READY",
                hardening=hardening,
            )

        if execution_id:
            platform_store.update_agent_execution_status(
                tenant_id=tenant_id,
                execution_id=execution_id,
                status="SUCCEEDED" if result.status == "success" else "FAILED",
                error=result.error,
            )
            execution = platform_store.get_agent_execution(
                tenant_id=tenant_id, execution_id=execution_id
            )
            if execution is not None and execution.assignment_id:
                from issue_fix_bot.platform.assignment_scheduler import (
                    complete_assignment_from_execution,
                )

                complete_assignment_from_execution(
                    platform_store,
                    tenant_id=tenant_id,
                    execution_id=execution_id,
                    repo_root=repo_root,
                    env=env if isinstance(env, dict) else None,
                    tick=True,
                )
            elif execution is not None:
                # Legacy one-shot without Assignment: keep prior instance terminal status.
                platform_store.update_agent_instance_status(
                    tenant_id=tenant_id,
                    instance_id=execution.agent_instance_id,
                    status="SUCCEEDED" if result.status == "success" else "FAILED",
                )

        return LocalSandboxRunResult(
            ok=result.status == "success",
            reason=(
                "local sandbox collected"
                if result.status == "success"
                else (result.error or "local sandbox failed")
            ),
            artifact_dir=str(artifact_dir),
            execution_id=execution_id,
            sandbox_id=sandbox_id,
            patch_file=result.patch_file,
            changed_files=list(result.changed_files or []),
        )
    except Exception as exc:  # noqa: BLE001
        if execution_id:
            platform_store.update_agent_execution_status(
                tenant_id=tenant_id,
                execution_id=execution_id,
                status="FAILED",
                error=f"{type(exc).__name__}: {exc}",
            )
            execution = platform_store.get_agent_execution(
                tenant_id=tenant_id, execution_id=execution_id
            )
            if execution is not None and execution.assignment_id:
                from issue_fix_bot.platform.assignment_scheduler import (
                    complete_assignment_from_execution,
                )

                complete_assignment_from_execution(
                    platform_store,
                    tenant_id=tenant_id,
                    execution_id=execution_id,
                    repo_root=repo_root,
                    env=env if isinstance(env, dict) else None,
                    tick=True,
                )
        if sandbox_id:
            platform_store.update_sandbox_instance_status(
                tenant_id=tenant_id,
                sandbox_id=sandbox_id,
                status="FAILED",
                error=f"{type(exc).__name__}: {exc}",
            )
        return LocalSandboxRunResult(
            ok=False,
            reason=f"{type(exc).__name__}: {exc}",
            artifact_dir=str(artifact_dir),
            execution_id=execution_id,
            sandbox_id=sandbox_id,
        )
