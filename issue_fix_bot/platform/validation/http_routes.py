"""HTTP routes for Validation Center (/api/validation/*)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from issue_fix_bot.platform.audit import record_audit
from issue_fix_bot.platform.config import PlatformSettings
from issue_fix_bot.platform.http_api import (
    PlatformContext,
    PlatformResponse,
    _json_bytes,
    require_user,
)
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.validation.models import (
    TestCaseRow,
    TestCaseRunRow,
    TestEvidenceRow,
    TestRunLogRow,
    TestRunRow,
    TestSuiteRow,
)
from issue_fix_bot.platform.validation.persistence import ValidationStore
from issue_fix_bot.platform.validation.run_manager import (
    create_and_enqueue_run,
    request_cancel,
)

_SUITE_ID_RE = re.compile(r"^/api/validation/suites/([^/]+)$")
_SUITE_CASES_RE = re.compile(r"^/api/validation/suites/([^/]+)/cases$")
_SUITE_RUNS_RE = re.compile(r"^/api/validation/suites/([^/]+)/runs$")
_CASE_ID_RE = re.compile(r"^/api/validation/cases/([^/]+)$")
_CASE_RUNS_RE = re.compile(r"^/api/validation/cases/([^/]+)/runs$")
_CASE_HISTORY_RE = re.compile(r"^/api/validation/cases/([^/]+)/history$")
_RUN_ID_RE = re.compile(r"^/api/validation/runs/([^/]+)$")
_RUN_CASES_RE = re.compile(r"^/api/validation/runs/([^/]+)/cases$")
_RUN_LOGS_RE = re.compile(r"^/api/validation/runs/([^/]+)/logs$")
_RUN_EVIDENCE_RE = re.compile(r"^/api/validation/runs/([^/]+)/evidence$")
_RUN_CANCEL_RE = re.compile(r"^/api/validation/runs/([^/]+)/cancel$")
_RUN_RETRY_RE = re.compile(r"^/api/validation/runs/([^/]+)/retry-failed$")
_ENV_ID_RE = re.compile(r"^/api/validation/environments/([^/]+)$")
_ENV_CHECK_RE = re.compile(r"^/api/validation/environments/([^/]+)/check$")


def _suite_dict(row: TestSuiteRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "key": row.key,
        "description": row.description,
        "category": row.category,
        "enabled": row.enabled,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _case_dict(row: TestCaseRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "suite_id": row.suite_id,
        "key": row.key,
        "name": row.name,
        "description": row.description,
        "test_type": row.test_type,
        "priority": row.priority,
        "executor_key": row.executor_key,
        "config": row.config,
        "required": row.required,
        "enabled": row.enabled,
        "sort_order": row.sort_order,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _run_dict(row: TestRunRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_type": row.run_type,
        "status": row.status,
        "suite_id": row.suite_id,
        "case_id": row.case_id,
        "environment_id": row.environment_id,
        "commit_sha": row.commit_sha,
        "queue_job_id": row.queue_job_id,
        "cancel_requested": row.cancel_requested,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
        "triggered_by": row.triggered_by,
        "summary": row.summary,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _case_run_dict(row: TestCaseRunRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "case_id": row.case_id,
        "status": row.status,
        "attempt": row.attempt,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
        "duration_ms": row.duration_ms,
        "result": row.result,
        "error_message": row.error_message,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _evidence_dict(row: TestEvidenceRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "case_run_id": row.case_run_id,
        "evidence_type": row.evidence_type,
        "storage_path": row.storage_path,
        "metadata": row.metadata,
        "checksum": row.checksum,
        "created_at": row.created_at,
    }


def _log_dict(row: TestRunLogRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "case_run_id": row.case_run_id,
        "level": row.level,
        "message": row.message,
        "created_at": row.created_at,
    }


def handle_validation_request(
    *,
    method: str,
    path: str,
    headers: dict[str, str],
    body: bytes,
    settings: PlatformSettings,
    store: PlatformStore,
    ctx: PlatformContext,
    repo_root: Path,
    env: dict[str, str] | None = None,
) -> PlatformResponse | None:
    parsed = urlparse(path)
    route = parsed.path
    query = parse_qs(parsed.query)
    if not route.startswith("/api/validation"):
        return None

    vstore = ValidationStore(store)

    if method == "GET" and route == "/api/validation/overview":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        vstore.ensure_builtins(ctx.tenant.id)
        return PlatformResponse(
            200, _json_bytes(vstore.overview(ctx.tenant.id))
        )

    if method == "GET" and route == "/api/validation/suites":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        vstore.ensure_builtins(ctx.tenant.id)
        category = (query.get("category") or [""])[0].strip() or None
        suites = vstore.list_suites(ctx.tenant.id, category=category)
        return PlatformResponse(
            200, _json_bytes({"suites": [_suite_dict(s) for s in suites]})
        )

    suite_cases = _SUITE_CASES_RE.match(route)
    if method == "GET" and suite_cases:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        suite = vstore.get_suite(tenant_id=ctx.tenant.id, suite_id=suite_cases.group(1))
        if suite is None:
            return PlatformResponse(404, _json_bytes({"error": "suite_not_found"}))
        cases = vstore.list_cases(ctx.tenant.id, suite_id=suite.id)
        return PlatformResponse(
            200,
            _json_bytes(
                {"suite": _suite_dict(suite), "cases": [_case_dict(c) for c in cases]}
            ),
        )

    suite_runs = _SUITE_RUNS_RE.match(route)
    if method == "POST" and suite_runs:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None and ctx.user is not None
        payload = _parse_json(body)
        sync = bool(payload.get("sync"))
        try:
            run = create_and_enqueue_run(
                store,
                tenant_id=ctx.tenant.id,
                repo_root=repo_root,
                run_type="SUITE",
                suite_id=suite_runs.group(1),
                environment_id=payload.get("environment_id"),
                triggered_by=ctx.user.login,
                sync=sync,
            )
        except ValueError as exc:
            return _value_error_response(exc)
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="validation.suite.run",
            resource_type="test_run",
            resource_id=run.id,
            detail={"suite_id": suite_runs.group(1), "sync": sync},
        )
        return PlatformResponse(
            200, _json_bytes({"ok": True, "run": _run_dict(run)})
        )

    suite_match = _SUITE_ID_RE.match(route)
    if method == "GET" and suite_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        suite = vstore.get_suite(tenant_id=ctx.tenant.id, suite_id=suite_match.group(1))
        if suite is None:
            return PlatformResponse(404, _json_bytes({"error": "suite_not_found"}))
        cases = vstore.list_cases(ctx.tenant.id, suite_id=suite.id)
        return PlatformResponse(
            200,
            _json_bytes(
                {"suite": _suite_dict(suite), "cases": [_case_dict(c) for c in cases]}
            ),
        )

    if method == "GET" and route == "/api/validation/cases":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        vstore.ensure_builtins(ctx.tenant.id)
        suite_id = (query.get("suite_id") or [""])[0].strip() or None
        cases = vstore.list_cases(ctx.tenant.id, suite_id=suite_id)
        return PlatformResponse(
            200, _json_bytes({"cases": [_case_dict(c) for c in cases]})
        )

    case_runs = _CASE_RUNS_RE.match(route)
    if method == "POST" and case_runs:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None and ctx.user is not None
        payload = _parse_json(body)
        sync = bool(payload.get("sync"))
        try:
            run = create_and_enqueue_run(
                store,
                tenant_id=ctx.tenant.id,
                repo_root=repo_root,
                run_type="CASE",
                case_id=case_runs.group(1),
                environment_id=payload.get("environment_id"),
                triggered_by=ctx.user.login,
                sync=sync,
            )
        except ValueError as exc:
            return _value_error_response(exc)
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="validation.case.run",
            resource_type="test_run",
            resource_id=run.id,
            detail={"case_id": case_runs.group(1), "sync": sync},
        )
        return PlatformResponse(
            200, _json_bytes({"ok": True, "run": _run_dict(run)})
        )

    case_history = _CASE_HISTORY_RE.match(route)
    if method == "GET" and case_history:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        case = vstore.get_case(tenant_id=ctx.tenant.id, case_id=case_history.group(1))
        if case is None:
            return PlatformResponse(404, _json_bytes({"error": "case_not_found"}))
        history = vstore.list_case_history(
            tenant_id=ctx.tenant.id, case_id=case.id, limit=50
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "case": _case_dict(case),
                    "history": [_case_run_dict(h) for h in history],
                }
            ),
        )

    case_match = _CASE_ID_RE.match(route)
    if method == "GET" and case_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        case = vstore.get_case(tenant_id=ctx.tenant.id, case_id=case_match.group(1))
        if case is None:
            return PlatformResponse(404, _json_bytes({"error": "case_not_found"}))
        suite = vstore.get_suite(tenant_id=ctx.tenant.id, suite_id=case.suite_id)
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "case": _case_dict(case),
                    "suite": _suite_dict(suite) if suite else None,
                }
            ),
        )

    if method == "GET" and route == "/api/validation/runs":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        status = (query.get("status") or [""])[0].strip() or None
        run_type = (query.get("run_type") or [""])[0].strip() or None
        limit = int((query.get("limit") or ["50"])[0] or 50)
        runs = vstore.list_runs(
            ctx.tenant.id, status=status, run_type=run_type, limit=limit
        )
        return PlatformResponse(
            200, _json_bytes({"runs": [_run_dict(r) for r in runs]})
        )

    if method == "POST" and route == "/api/validation/runs":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None and ctx.user is not None
        payload = _parse_json(body)
        run_type = str(payload.get("run_type") or "").strip().upper()
        sync = bool(payload.get("sync"))
        try:
            run = create_and_enqueue_run(
                store,
                tenant_id=ctx.tenant.id,
                repo_root=repo_root,
                run_type=run_type,
                suite_id=payload.get("suite_id"),
                case_id=payload.get("case_id"),
                environment_id=payload.get("environment_id"),
                triggered_by=ctx.user.login,
                sync=sync,
            )
        except ValueError as exc:
            return _value_error_response(exc)
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="validation.run.create",
            resource_type="test_run",
            resource_id=run.id,
            detail={"run_type": run_type, "sync": sync},
        )
        return PlatformResponse(
            200, _json_bytes({"ok": True, "run": _run_dict(run)})
        )

    run_cases = _RUN_CASES_RE.match(route)
    if method == "GET" and run_cases:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        run = vstore.get_run(tenant_id=ctx.tenant.id, run_id=run_cases.group(1))
        if run is None:
            return PlatformResponse(404, _json_bytes({"error": "run_not_found"}))
        case_runs = vstore.list_case_runs(tenant_id=ctx.tenant.id, run_id=run.id)
        cases = {c.id: c for c in vstore.list_cases(ctx.tenant.id)}
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "run": _run_dict(run),
                    "case_runs": [
                        {
                            **_case_run_dict(cr),
                            "case": _case_dict(cases[cr.case_id])
                            if cr.case_id in cases
                            else None,
                        }
                        for cr in case_runs
                    ],
                }
            ),
        )

    run_logs = _RUN_LOGS_RE.match(route)
    if method == "GET" and run_logs:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        run = vstore.get_run(tenant_id=ctx.tenant.id, run_id=run_logs.group(1))
        if run is None:
            return PlatformResponse(404, _json_bytes({"error": "run_not_found"}))
        after_id = int((query.get("after_id") or ["0"])[0] or 0)
        logs = vstore.list_logs(
            tenant_id=ctx.tenant.id, run_id=run.id, after_id=after_id
        )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "run_id": run.id,
                    "status": run.status,
                    "logs": [_log_dict(item) for item in logs],
                }
            ),
        )

    run_evidence = _RUN_EVIDENCE_RE.match(route)
    if method == "GET" and run_evidence:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        run = vstore.get_run(tenant_id=ctx.tenant.id, run_id=run_evidence.group(1))
        if run is None:
            return PlatformResponse(404, _json_bytes({"error": "run_not_found"}))
        evidence = vstore.list_evidence(tenant_id=ctx.tenant.id, run_id=run.id)
        return PlatformResponse(
            200,
            _json_bytes({"evidence": [_evidence_dict(e) for e in evidence]}),
        )

    run_cancel = _RUN_CANCEL_RE.match(route)
    if method == "POST" and run_cancel:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None and ctx.user is not None
        try:
            run = request_cancel(
                store,
                tenant_id=ctx.tenant.id,
                run_id=run_cancel.group(1),
                repo_root=repo_root,
            )
        except ValueError as exc:
            return _value_error_response(exc)
        record_audit(
            store,
            tenant_id=ctx.tenant.id,
            user_id=ctx.user.id,
            action="validation.run.cancel",
            resource_type="test_run",
            resource_id=run.id,
            detail={"status": run.status},
        )
        return PlatformResponse(
            200, _json_bytes({"ok": True, "run": _run_dict(run)})
        )

    run_retry = _RUN_RETRY_RE.match(route)
    if method == "POST" and run_retry:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None and ctx.user is not None
        original = vstore.get_run(
            tenant_id=ctx.tenant.id, run_id=run_retry.group(1)
        )
        if original is None:
            return PlatformResponse(404, _json_bytes({"error": "run_not_found"}))
        # P0: re-run whole suite/case scope (failed-only selection in later phase).
        try:
            run = create_and_enqueue_run(
                store,
                tenant_id=ctx.tenant.id,
                repo_root=repo_root,
                run_type=original.run_type,
                suite_id=original.suite_id,
                case_id=original.case_id,
                environment_id=original.environment_id,
                triggered_by=ctx.user.login,
                sync=bool(_parse_json(body).get("sync")),
            )
        except ValueError as exc:
            return _value_error_response(exc)
        return PlatformResponse(
            200,
            _json_bytes(
                {"ok": True, "run": _run_dict(run), "retried_from": original.id}
            ),
        )

    run_match = _RUN_ID_RE.match(route)
    if method == "GET" and run_match:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        run = vstore.get_run(tenant_id=ctx.tenant.id, run_id=run_match.group(1))
        if run is None:
            return PlatformResponse(404, _json_bytes({"error": "run_not_found"}))
        case_runs = vstore.list_case_runs(tenant_id=ctx.tenant.id, run_id=run.id)
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "run": _run_dict(run),
                    "case_runs": [_case_run_dict(cr) for cr in case_runs],
                }
            ),
        )

    if method == "GET" and route == "/api/validation/environments":
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        envs = vstore.list_environments(ctx.tenant.id)
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "environments": [
                        {
                            "id": e.id,
                            "name": e.name,
                            "environment_type": e.environment_type,
                            "config": e.config,
                            "credential_configured": bool(e.credential_ref),
                            "status": e.status,
                            "created_at": e.created_at,
                            "updated_at": e.updated_at,
                        }
                        for e in envs
                    ]
                }
            ),
        )

    env_check = _ENV_CHECK_RE.match(route)
    if method == "POST" and env_check:
        denied = require_user(ctx)
        if denied:
            return denied
        assert ctx.tenant is not None
        from issue_fix_bot.platform.validation.run_manager import evaluate_environment

        environment = vstore.get_environment(
            tenant_id=ctx.tenant.id, environment_id=env_check.group(1)
        )
        if environment is None:
            return PlatformResponse(404, _json_bytes({"error": "environment_not_found"}))
        payload = _parse_json(body)
        # Optional: mark unavailable for testing / ops (`{"status":"UNAVAILABLE"}`)
        desired = str(payload.get("status") or "").strip().upper()
        if desired in {"AVAILABLE", "UNAVAILABLE", "READY", "ERROR", "DOWN", "OFFLINE"}:
            cfg = dict(environment.config or {})
            if "force_unavailable" in payload:
                cfg["force_unavailable"] = bool(payload.get("force_unavailable"))
            environment = (
                vstore.update_environment_status(
                    tenant_id=ctx.tenant.id,
                    environment_id=environment.id,
                    status=desired,
                    config=cfg,
                )
                or environment
            )
        elif "force_unavailable" in payload:
            cfg = dict(environment.config or {})
            cfg["force_unavailable"] = bool(payload.get("force_unavailable"))
            environment = (
                vstore.update_environment_status(
                    tenant_id=ctx.tenant.id,
                    environment_id=environment.id,
                    status=environment.status,
                    config=cfg,
                )
                or environment
            )
        ok, checks = evaluate_environment(environment)
        checks = [
            {
                "id": "db",
                "ok": True,
                "message": "platform sqlite available",
            },
            {
                "id": "type",
                "ok": True,
                "message": f"environment_type={environment.environment_type}",
            },
            *checks,
        ]
        if not ok:
            vstore.update_environment_status(
                tenant_id=ctx.tenant.id,
                environment_id=environment.id,
                status="UNAVAILABLE",
                config=environment.config,
            )
        return PlatformResponse(
            200,
            _json_bytes(
                {
                    "ok": ok,
                    "environment_id": environment.id,
                    "status": "UNAVAILABLE" if not ok else environment.status,
                    "checks": checks,
                }
            ),
        )

    if route.startswith("/api/validation"):
        return PlatformResponse(404, _json_bytes({"error": "not_found"}))
    return None


def _parse_json(body: bytes) -> dict[str, Any]:
    if not body:
        return {}
    try:
        data = json.loads(body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _value_error_response(exc: ValueError) -> PlatformResponse:
    code = str(exc) or "invalid_request"
    status = 404 if code.endswith("not_found") else 400
    if code in {"run_not_cancellable"}:
        status = 409
    return PlatformResponse(status, _json_bytes({"error": code}))
