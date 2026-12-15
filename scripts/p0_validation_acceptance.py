#!/usr/bin/env python3
# ruff: noqa: E402
"""Strict P0 Validation Center acceptance harness.

Does NOT mock Queue/Worker/persistence. Injects isolated P0 demo cases only
inside a temporary workspace. Writes JSON results for the report.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
import traceback
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.validation.models import CaseContext, CaseResult
from issue_fix_bot.platform.validation.persistence import ValidationStore
from issue_fix_bot.platform.validation.registry import register_case
from issue_fix_bot.platform.validation.run_manager import create_and_enqueue_run, request_cancel
from issue_fix_bot.platform.validation.runner import execute_validation_run, process_validation_job
from issue_fix_bot.queue import create_job_queue, load_queue_settings, process_one_job


@dataclass
class CaseResultRecord:
    id: str
    name: str
    status: str  # PASSED | FAILED | BLOCKED | NOT_RUN
    detail: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)


RESULTS: list[CaseResultRecord] = []


def _record(case_id: str, name: str, status: str, detail: str = "", **evidence: Any) -> None:
    RESULTS.append(
        CaseResultRecord(
            id=case_id,
            name=name,
            status=status,
            detail=detail,
            evidence=evidence,
        )
    )
    print(f"[{status}] {case_id} {name}: {detail}")


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _write_fleet(tmp: Path) -> None:
    github = tmp / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\n"
        "queue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )


def _boot(tmp: Path):
    _write_fleet(tmp)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "p0-accept-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 42, "login": "p0-auditor", "name": "P0 Auditor", "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(
        settings=settings, session_id=session.id, max_age_seconds=3600
    )
    headers = {"Cookie": cookie.split(";", 1)[0]}
    return headers, user, tenant


def _api(method: str, path: str, *, settings, store, env, repo_root, headers, body: bytes = b""):
    return handle_platform_request(
        method=method,
        path=path,
        headers=headers,
        body=body,
        settings=settings,
        store=store,
        env=env,
        repo_root=repo_root,
    )


def _json(resp) -> dict[str, Any]:
    return json.loads(resp.body.decode("utf-8") if isinstance(resp.body, bytes) else resp.body)


class _FailDemo:
    key = "TC-P0-FAIL-DEMO"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        return {"left": 1, "right": 2}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        ok = int(result["left"]) == int(result["right"])
        return CaseResult(
            ok=ok,
            assertions=[
                {
                    "name": "intentional_failure",
                    "expected": result["right"],
                    "actual": result["left"],
                    "passed": ok,
                }
            ],
            message="intentional assert 1==2" if not ok else "unexpected pass",
            error=None if ok else "AssertionError: 1 == 2",
        )

    def cleanup(self, context: CaseContext) -> None:
        return None


class _CancelDemo:
    key = "TC-P0-CANCEL-DEMO"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        # Long sleep: cancel checked only BETWEEN cases, so a single long case
        # cannot be interrupted mid-execute by current runner design.
        time.sleep(float((context.config or {}).get("sleep_seconds", 8)))
        return {"slept": True}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        return CaseResult(ok=True, message="slept", assertions=[{"name": "slept", "passed": True}])

    def cleanup(self, context: CaseContext) -> None:
        marker = Path(context.evidence_dir) / "cleanup_ran.txt"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("cleanup_ok\n", encoding="utf-8")


class _ExceptionDemo:
    key = "TC-P0-EXCEPTION-DEMO"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        raise RuntimeError("p0_executor_boom")

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        return CaseResult(ok=True, message="should not reach")

    def cleanup(self, context: CaseContext) -> None:
        return None


class _PassPad:
    """Short pad case so cancel can be observed between cases."""

    key = "TC-P0-PASS-PAD"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        return {"ok": True}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        return CaseResult(ok=True, message="pad ok", assertions=[{"name": "pad", "passed": True}])

    def cleanup(self, context: CaseContext) -> None:
        return None


P0_INFRA_SUITE = {
    "key": "p0_infra",
    "name": "P0 验收专用（非业务）",
    "description": "仅用于验证中心基础设施验收，禁止当作业务能力通过证明。",
    "category": "p0_acceptance",
    "cases": [
        {
            "key": "TC-P0-FAIL-DEMO",
            "name": "故意失败演示",
            "description": "assert 1==2 风格失败路径",
            "test_type": "unit",
            "priority": "P0",
            "executor_key": "TC-P0-FAIL-DEMO",
            "required": True,
            "sort_order": 0,
        },
        {
            "key": "TC-P0-EXCEPTION-DEMO",
            "name": "执行器异常演示",
            "description": "executor 抛异常应 FAILED 并留 traceback 证据",
            "test_type": "unit",
            "priority": "P0",
            "executor_key": "TC-P0-EXCEPTION-DEMO",
            "required": True,
            "sort_order": 1,
        },
        {
            "key": "TC-P0-PASS-PAD",
            "name": "短通过垫片",
            "description": "给取消场景做前导用例",
            "test_type": "unit",
            "priority": "P0",
            "executor_key": "TC-P0-PASS-PAD",
            "required": False,
            "sort_order": 2,
        },
        {
            "key": "TC-P0-CANCEL-DEMO",
            "name": "长时间取消演示",
            "description": "sleep 以便观察取消",
            "test_type": "unit",
            "priority": "P0",
            "executor_key": "TC-P0-CANCEL-DEMO",
            "config": {"sleep_seconds": 12},
            "required": False,
            "sort_order": 3,
        },
    ],
}


def _ensure_p0_infra(vstore: ValidationStore, tenant_id: int) -> None:
    register_case(_FailDemo())
    register_case(_ExceptionDemo())
    register_case(_PassPad())
    register_case(_CancelDemo())
    vstore.upsert_suite_definition(tenant_id=tenant_id, spec=P0_INFRA_SUITE)


def _sql_dump(db_path: Path, run_id: str) -> dict[str, Any]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        run = conn.execute("SELECT * FROM test_runs WHERE id=?", (run_id,)).fetchone()
        case_runs = conn.execute(
            "SELECT * FROM test_case_runs WHERE run_id=? ORDER BY created_at",
            (run_id,),
        ).fetchall()
        logs = conn.execute(
            "SELECT id, level, message FROM test_run_logs WHERE run_id=? ORDER BY id",
            (run_id,),
        ).fetchall()
        evidence = conn.execute(
            "SELECT id, evidence_type, storage_path, checksum FROM test_evidence WHERE run_id=?",
            (run_id,),
        ).fetchall()
        return {
            "run": dict(run) if run else None,
            "case_runs": [dict(r) for r in case_runs],
            "logs": [dict(r) for r in logs],
            "evidence": [dict(r) for r in evidence],
        }
    finally:
        conn.close()


def run_acceptance(tmp: Path, out_dir: Path) -> dict[str, Any]:
    settings, store, env = _boot(tmp)
    headers, user, tenant = _auth(settings, store)
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    _ensure_p0_infra(vstore, tenant.id)

    # ---------- P0-001 overview ----------
    try:
        resp = _api(
            "GET",
            "/api/validation/overview",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers=headers,
        )
        body = _json(resp)
        smoke = next(m for m in body["modules"] if m["key"] == "smoke")
        assert resp.status == 200
        assert body["total_cases"] >= 3
        assert smoke["status"] == "NOT_RUN"
        assert smoke["passed"] == 0
        _record(
            "P0-001",
            "验证概览加载",
            "PASSED",
            f"total_cases={body['total_cases']}, smoke=NOT_RUN",
            overview=body,
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-001", "验证概览加载", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-002 suites ----------
    try:
        resp = _api(
            "GET",
            "/api/validation/suites",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers=headers,
        )
        suites = _json(resp)["suites"]
        assert resp.status == 200
        keys = {s["key"] for s in suites}
        assert "smoke" in keys
        assert all(s["id"].startswith("suite_") for s in suites)
        _record(
            "P0-002",
            "测试套件列表",
            "PASSED",
            f"suites={sorted(keys)}",
            suite_ids=[s["id"] for s in suites],
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-002", "测试套件列表", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-003 case detail ----------
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
        assert case is not None
        resp = _api(
            "GET",
            f"/api/validation/cases/{case.id}",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers=headers,
        )
        detail = _json(resp)
        assert resp.status == 200
        assert detail["case"]["id"] == case.id
        assert detail["case"]["key"] == "TC-SMOKE-001"
        hist = _api(
            "GET",
            f"/api/validation/cases/{case.id}/history",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers=headers,
        )
        hist_body = _json(hist)
        assert hist_body["history"] == []
        _record(
            "P0-003",
            "测试用例详情与空历史",
            "PASSED",
            f"case_id={case.id}, history_empty=True",
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-003", "测试用例详情与空历史", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-004 success real execution ----------
    success_run_id = None
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
        assert case is not None
        before = time.time()
        resp = _api(
            "POST",
            f"/api/validation/cases/{case.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": True}).encode(),
        )
        run = _json(resp)["run"]
        elapsed = time.time() - before
        success_run_id = run["id"]
        db = _sql_dump(Path(settings.db_path), run["id"])
        assert resp.status == 200
        assert run["status"] == "PASSED"
        assert run["id"].startswith("trun_")
        assert db["run"]["status"] == "PASSED"
        assert db["case_runs"] and db["case_runs"][0]["status"] == "PASSED"
        assert db["case_runs"][0]["duration_ms"] is not None
        assert any("开始用例：TC-SMOKE-001" in x["message"] for x in db["logs"])
        # Prove not fake: result payload has assertion actual==2
        result = json.loads(db["case_runs"][0]["result_json"] or "{}")
        assert result["assertions"][0]["actual"] == 2
        _record(
            "P0-004",
            "成功用例真实执行并通过",
            "PASSED",
            (
                f"run_id={run['id']}, duration_ms={db['case_runs'][0]['duration_ms']}, "
                f"wall_s={elapsed:.3f}"
            ),
            run_id=run["id"],
            db=db,
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-004", "成功用例真实执行并通过", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-005 failure real execution ----------
    try:
        fail_case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-FAIL-DEMO")
        assert fail_case is not None
        resp = _api(
            "POST",
            f"/api/validation/cases/{fail_case.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": True}).encode(),
        )
        run = _json(resp)["run"]
        db = _sql_dump(Path(settings.db_path), run["id"])
        assert run["status"] == "FAILED"
        assert db["run"]["status"] == "FAILED"
        assert db["case_runs"][0]["status"] == "FAILED"
        assert "1 == 2" in (db["case_runs"][0]["error_message"] or "")
        assert run["status"] != "PASSED"
        _record(
            "P0-005",
            "失败用例真实执行并失败",
            "PASSED",
            f"run_id={run['id']}, error={db['case_runs'][0]['error_message']}",
            run_id=run["id"],
            db_status=db["run"]["status"],
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-005", "失败用例真实执行并失败", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-006 persistence after re-fetch ----------
    try:
        assert success_run_id
        snap1 = _sql_dump(Path(settings.db_path), success_run_id)
        resp = _api(
            "GET",
            f"/api/validation/runs/{success_run_id}",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers=headers,
        )
        run = _json(resp)["run"]
        snap2 = _sql_dump(Path(settings.db_path), success_run_id)
        assert run["status"] == "PASSED"
        assert snap1["run"]["started_at"] == snap2["run"]["started_at"]
        assert snap1["run"]["finished_at"] == snap2["run"]["finished_at"]
        assert len(snap1["logs"]) == len(snap2["logs"])
        _record(
            "P0-006",
            "测试结果持久化",
            "PASSED",
            f"run_id={success_run_id} re-fetch stable",
            started_at=snap2["run"]["started_at"],
            finished_at=snap2["run"]["finished_at"],
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-006", "测试结果持久化", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-007 logs + evidence ----------
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-002")
        assert case is not None
        resp = _api(
            "POST",
            f"/api/validation/cases/{case.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": True}).encode(),
        )
        run = _json(resp)["run"]
        logs = _json(
            _api(
                "GET",
                f"/api/validation/runs/{run['id']}/logs",
                settings=settings,
                store=store,
                env=env,
                repo_root=tmp,
                headers=headers,
            )
        )["logs"]
        evidence = _json(
            _api(
                "GET",
                f"/api/validation/runs/{run['id']}/evidence",
                settings=settings,
                store=store,
                env=env,
                repo_root=tmp,
                headers=headers,
            )
        )["evidence"]
        db = _sql_dump(Path(settings.db_path), run["id"])
        assert logs
        assert evidence
        path = evidence[0].get("storage_path")
        assert path and Path(path).is_file()
        assert Path(path).read_text(encoding="utf-8")
        assert evidence[0].get("checksum") or db["evidence"][0].get("checksum")
        _record(
            "P0-007",
            "运行日志和证据",
            "PASSED",
            f"logs={len(logs)}, evidence_file={path}",
            checksum=evidence[0].get("checksum") or db["evidence"][0].get("checksum"),
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-007", "运行日志和证据", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-008 cancel ----------
    # A) queued cancel (must stop before worker)
    # B) mid-suite cancel between cases (cooperative)
    # C) mid-case cancel while long sleep (expect FAIL of "true process stop" if only DB flag)
    try:
        suite = vstore.get_suite_by_key(tenant_id=tenant.id, key="p0_infra")
        assert suite is not None
        queued = create_and_enqueue_run(
            store,
            tenant_id=tenant.id,
            repo_root=tmp,
            run_type="SUITE",
            suite_id=suite.id,
            triggered_by="p0-auditor",
            sync=False,
        )
        assert queued.status == "QUEUED" and queued.queue_job_id
        qset = load_queue_settings(repo_root=tmp)
        queue = create_job_queue(qset)
        job_before = queue.load(queued.queue_job_id)
        cancelled = request_cancel(
            store, tenant_id=tenant.id, run_id=queued.id, repo_root=tmp
        )
        job_after = queue.load(queued.queue_job_id)
        assert cancelled.status == "CANCELLED"
        assert job_after is not None and job_after.status == "dead"
        # Ensure worker would not resurrect success
        ok, reason = process_validation_job(
            job_after, repo_root=tmp, store=store
        )
        final = vstore.get_run(tenant_id=tenant.id, run_id=queued.id)
        assert final is not None and final.status == "CANCELLED"
        assert final.status != "PASSED"
        _record(
            "P0-008a",
            "取消 QUEUED 任务并杀死 queue job",
            "PASSED",
            (
                f"run={queued.id}, job {job_before.status}->{job_after.status}, "
                f"process_after={ok}/{reason}"
            ),
        )
    except Exception as exc:  # noqa: BLE001
        _record(
            "P0-008a",
            "取消 QUEUED 任务并杀死 queue job",
            "FAILED",
            f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )

    try:
        # Mid-run cancel between cases: run PASS-PAD then CANCEL-DEMO; cancel after start in thread
        suite = vstore.get_suite_by_key(tenant_id=tenant.id, key="p0_infra")
        assert suite is not None
        # Build a 2-case run: pad + cancel-demo only
        pad = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-PASS-PAD")
        longc = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-CANCEL-DEMO")
        assert pad and longc
        run = vstore.create_run(
            tenant_id=tenant.id,
            run_type="SUITE",
            suite_id=suite.id,
            environment_id=vstore.ensure_default_environment(tenant.id).id,
            triggered_by="p0-auditor",
        )
        vstore.create_case_run(tenant_id=tenant.id, run_id=run.id, case_id=pad.id)
        vstore.create_case_run(tenant_id=tenant.id, run_id=run.id, case_id=longc.id)

        cancel_done = {"ok": False, "status": None}

        def _cancel_later() -> None:
            time.sleep(0.3)
            updated = request_cancel(
                store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp
            )
            cancel_done["ok"] = True
            cancel_done["status"] = updated.status

        th = threading.Thread(target=_cancel_later, daemon=True)
        th.start()
        finished = execute_validation_run(
            store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp
        )
        th.join(timeout=5)
        db = _sql_dump(Path(settings.db_path), run.id)
        statuses = [cr["status"] for cr in db["case_runs"]]
        # Cooperative cancel: if cancel arrives during long case, long case may still PASS
        # then remaining skipped; or if between cases, long becomes CANCELLED.
        mid_case_interrupted = (
            any(s == "CANCELLED" for s in statuses) and finished.status == "CANCELLED"
        )
        only_db_flag = finished.cancel_requested and finished.status == "PASSED"
        if mid_case_interrupted and not only_db_flag:
            _record(
                "P0-008b",
                "运行中取消（用例间协作式）",
                "PASSED",
                f"final={finished.status}, case_statuses={statuses}",
                case_statuses=statuses,
            )
        elif finished.status == "CANCELLED":
            _record(
                "P0-008b",
                "运行中取消（用例间协作式）",
                "PASSED",
                f"final=CANCELLED, case_statuses={statuses}",
                case_statuses=statuses,
            )
        else:
            _record(
                "P0-008b",
                "运行中取消（用例间协作式）",
                "FAILED",
                (
                    f"expected CANCELLED, got {finished.status}, "
                    f"cases={statuses}, cancel_done={cancel_done}"
                ),
            )
    except Exception as exc:  # noqa: BLE001
        _record(
            "P0-008b",
            "运行中取消（用例间协作式）",
            "FAILED",
            f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )

    try:
        # Mid-case: cancel during sleep of single long case — current design cannot interrupt
        longc = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-CANCEL-DEMO")
        assert longc is not None
        run = create_and_enqueue_run(
            store,
            tenant_id=tenant.id,
            repo_root=tmp,
            run_type="CASE",
            case_id=longc.id,
            triggered_by="p0-auditor",
            sync=False,
        )
        started = {"t": None}

        def _run() -> None:
            started["t"] = time.time()
            execute_validation_run(
                store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp
            )

        th = threading.Thread(target=_run, daemon=True)
        th.start()
        # wait until RUNNING
        for _ in range(50):
            cur = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
            if cur and cur.status == "RUNNING":
                break
            time.sleep(0.05)
        request_cancel(store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp)
        th.join(timeout=20)
        final = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
        assert final is not None
        # Strict criterion: process must stop OR at least not finish as PASSED after cancel.
        # Current runner only checks cancel between cases, so single long case often still PASSED.
        if final.status == "CANCELLED":
            _record(
                "P0-008c",
                "单用例执行中取消（进程级）",
                "PASSED",
                "CANCELLED during long case",
            )
        elif final.status == "PASSED" and final.cancel_requested:
            _record(
                "P0-008c",
                "单用例执行中取消（进程级）",
                "FAILED",
                "SEVERE: cancel_requested=True but run finished PASSED — "
                "cancel is DB-flag only for in-case execution",
                final_status=final.status,
                cancel_requested=final.cancel_requested,
                summary=final.summary,
            )
        else:
            _record(
                "P0-008c",
                "单用例执行中取消（进程级）",
                "FAILED",
                f"unexpected final={final.status}, cancel_requested={final.cancel_requested}",
            )
    except Exception as exc:  # noqa: BLE001
        _record(
            "P0-008c",
            "单用例执行中取消（进程级）",
            "FAILED",
            f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )

    # Aggregate P0-008
    parts = [r for r in RESULTS if r.id.startswith("P0-008")]
    if parts and all(p.status == "PASSED" for p in parts):
        _record("P0-008", "取消测试能真正停止执行", "PASSED", "queued+mid-suite+mid-case all ok")
    elif any(p.status == "FAILED" for p in parts):
        _record(
            "P0-008",
            "取消测试能真正停止执行",
            "FAILED",
            "see P0-008a/b/c; mid-case process stop is required by acceptance criteria",
        )
    else:
        _record("P0-008", "取消测试能真正停止执行", "BLOCKED", "subcases incomplete")

    # ---------- P0-009 duplicate submit ----------
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
        assert case is not None
        r1 = _api(
            "POST",
            f"/api/validation/cases/{case.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": False}).encode(),
        )
        r2 = _api(
            "POST",
            f"/api/validation/cases/{case.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": False}).encode(),
        )
        run1 = _json(r1)["run"]
        run2 = _json(r2)["run"]
        # Frontend has busy flag; backend has NO idempotency — double create succeeds.
        if run1["id"] != run2["id"]:
            _record(
                "P0-009",
                "重复提交防护",
                "FAILED",
                f"backend created two runs without idempotency: {run1['id']} and {run2['id']}",
                run_ids=[run1["id"], run2["id"]],
            )
        else:
            _record("P0-009", "重复提交防护", "PASSED", "same run id returned")
    except Exception as exc:  # noqa: BLE001
        _record("P0-009", "重复提交防护", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-010 worker unavailable ----------
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
        assert case is not None
        run = create_and_enqueue_run(
            store,
            tenant_id=tenant.id,
            repo_root=tmp,
            run_type="CASE",
            case_id=case.id,
            triggered_by="p0-auditor",
            sync=False,
        )
        # Do NOT start worker. Status must remain QUEUED, not fake PASSED.
        again = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
        assert again is not None
        if again.status == "PASSED":
            _record(
                "P0-010",
                "Worker 不可用时不假成功",
                "FAILED",
                "run marked PASSED without worker — fake success",
            )
        elif again.status == "QUEUED" and again.queue_job_id:
            _record(
                "P0-010",
                "Worker 不可用时不假成功",
                "PASSED",
                f"stayed QUEUED with queue_job_id={again.queue_job_id}",
            )
        else:
            _record(
                "P0-010",
                "Worker 不可用时不假成功",
                "FAILED",
                f"unexpected status={again.status}",
            )
    except Exception as exc:  # noqa: BLE001
        _record("P0-010", "Worker 不可用时不假成功", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-011 refresh / state recovery (API equivalent) ----------
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
        assert case is not None
        run = create_and_enqueue_run(
            store,
            tenant_id=tenant.id,
            repo_root=tmp,
            run_type="CASE",
            case_id=case.id,
            triggered_by="p0-auditor",
            sync=False,
        )
        # Simulate worker after "page refresh" — DB is source of truth
        qset = load_queue_settings(repo_root=tmp)
        queue = create_job_queue(qset)
        job = process_one_job(queue, repo_root=tmp)
        assert job is not None
        refreshed = _json(
            _api(
                "GET",
                f"/api/validation/runs/{run.id}",
                settings=settings,
                store=store,
                env=env,
                repo_root=tmp,
                headers=headers,
            )
        )["run"]
        assert refreshed["status"] == "PASSED"
        assert refreshed["id"] == run.id
        _record(
            "P0-011",
            "刷新后可恢复运行状态（API/DB）",
            "PASSED",
            f"run={run.id} recovered as PASSED after worker",
            queue_job_status=job.status,
        )
    except Exception as exc:  # noqa: BLE001
        _record(
            "P0-011",
            "刷新后可恢复运行状态（API/DB）",
            "FAILED",
            f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )

    # ---------- P0-012 SSE reconnect ----------
    # Implementation uses HTTP polling with after_id, not SSE.
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-001")
        assert case is not None
        resp = _api(
            "POST",
            f"/api/validation/cases/{case.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": True}).encode(),
        )
        run_id = _json(resp)["run"]["id"]
        first = _json(
            _api(
                "GET",
                f"/api/validation/runs/{run_id}/logs?after_id=0",
                settings=settings,
                store=store,
                env=env,
                repo_root=tmp,
                headers=headers,
            )
        )
        assert first["logs"]
        last_id = first["logs"][-1]["id"]
        second = _json(
            _api(
                "GET",
                f"/api/validation/runs/{run_id}/logs?after_id={last_id}",
                settings=settings,
                store=store,
                env=env,
                repo_root=tmp,
                headers=headers,
            )
        )
        # Polling resume works; SSE itself is NOT implemented.
        _record(
            "P0-012",
            "SSE 断线重连",
            "FAILED",
            "No SSE endpoint (text/event-stream). Frontend uses 1.2s HTTP polling via after_id; "
            f"polling resume works (after_id={last_id}, delta={len(second['logs'])}). "
            "Acceptance asked for SSE reconnect — mark FAILED for missing SSE, note polling OK.",
            polling_ok=True,
            sse_implemented=False,
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-012", "SSE 断线重连", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-013 timeout ----------
    try:
        # Search code path: TIMEOUT is referenced in status sets but never assigned by runner.
        import inspect

        from issue_fix_bot.platform.validation import runner as runner_mod

        src = inspect.getsource(runner_mod)
        assigns_timeout = 'status = "TIMEOUT"' in src or 'final_status = "TIMEOUT"' in src
        if assigns_timeout:
            _record(
                "P0-013",
                "测试超时",
                "NOT_RUN",
                "TIMEOUT path exists but no demo case exercised",
            )
        else:
            _record(
                "P0-013",
                "测试超时",
                "FAILED",
                "TIMEOUT appears in schema/status vocabulary but runner never sets TIMEOUT; "
                "no timeout enforcement found",
            )
    except Exception as exc:  # noqa: BLE001
        _record("P0-013", "测试超时", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-014 executor exception ----------
    try:
        exc_case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-EXCEPTION-DEMO")
        assert exc_case is not None
        resp = _api(
            "POST",
            f"/api/validation/cases/{exc_case.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": True}).encode(),
        )
        run = _json(resp)["run"]
        db = _sql_dump(Path(settings.db_path), run["id"])
        assert run["status"] == "FAILED"
        assert "p0_executor_boom" in (db["case_runs"][0]["error_message"] or "")
        assert db["evidence"], "traceback evidence required"
        ev_path = db["evidence"][0]["storage_path"]
        assert ev_path and Path(ev_path).is_file()
        assert "RuntimeError" in Path(ev_path).read_text(encoding="utf-8")
        _record(
            "P0-014",
            "执行异常处理",
            "PASSED",
            f"FAILED with traceback evidence at {ev_path}",
        )
    except Exception as exc:  # noqa: BLE001
        _record("P0-014", "执行异常处理", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- P0-015 cleanup ----------
    try:
        # cleanup() is called by runner; verify via cancel-demo cleanup marker after sync run
        longc = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-P0-CANCEL-DEMO")
        assert longc is not None
        # shorten sleep via temporary config overwrite in DB
        with store.db.connect() as conn:
            conn.execute(
                "UPDATE test_cases SET config_json=? WHERE id=?",
                (json.dumps({"sleep_seconds": 0.2}), longc.id),
            )
            conn.commit()
        resp = _api(
            "POST",
            f"/api/validation/cases/{longc.id}/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=json.dumps({"sync": True}).encode(),
        )
        run = _json(resp)["run"]
        marker = (
            tmp
            / ".issue-fix-bot"
            / "validation-evidence"
            / run["id"]
            / "TC-P0-CANCEL-DEMO"
            / "cleanup_ran.txt"
        )
        if run["status"] == "PASSED" and marker.is_file():
            _record(
                "P0-015",
                "资源清理",
                "PASSED",
                f"cleanup hook ran: {marker}",
            )
        else:
            _record(
                "P0-015",
                "资源清理",
                "FAILED",
                f"status={run['status']}, marker_exists={marker.is_file()}",
            )
    except Exception as exc:  # noqa: BLE001
        _record("P0-015", "资源异常清理", "FAILED", f"{type(exc).__name__}: {exc}")

    # ---------- missing case ----------
    try:
        resp = _api(
            "GET",
            "/api/validation/cases/tcase_does_not_exist",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers=headers,
        )
        body = _json(resp)
        assert resp.status == 404
        assert body.get("error") == "case_not_found"
        bad_run = _api(
            "POST",
            "/api/validation/cases/tcase_does_not_exist/runs",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp,
            headers={**headers, "Content-Type": "application/json"},
            body=b"{}",
        )
        assert bad_run.status == 404
        _record(
            "P0-010x",
            "测试用例不存在返回明确错误",
            "PASSED",
            "GET/POST missing case → 404 case_not_found",
        )
    except Exception as exc:  # noqa: BLE001
        _record(
            "P0-010x",
            "测试用例不存在返回明确错误",
            "FAILED",
            f"{type(exc).__name__}: {exc}",
        )

    # ---------- real queue worker consume path ----------
    try:
        case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-SMOKE-003")
        assert case is not None
        run = create_and_enqueue_run(
            store,
            tenant_id=tenant.id,
            repo_root=tmp,
            run_type="CASE",
            case_id=case.id,
            triggered_by="p0-auditor",
            sync=False,
        )
        qset = load_queue_settings(repo_root=tmp)
        queue = create_job_queue(qset)
        job = queue.load(run.queue_job_id) if run.queue_job_id else None
        assert job is not None and job.status == "pending"
        processed = process_one_job(queue, repo_root=tmp)
        assert processed is not None
        final = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
        assert final is not None and final.status == "PASSED"
        db = _sql_dump(Path(settings.db_path), run.id)
        assert db["logs"]
        _record(
            "P0-QWORKER",
            "Queue 投递 + Worker 真实消费",
            "PASSED",
            f"job {job.id} pending→{processed.status}, run={final.status}",
            queue_job_id=job.id,
            run_id=run.id,
        )
    except Exception as exc:  # noqa: BLE001
        _record(
            "P0-QWORKER",
            "Queue 投递 + Worker 真实消费",
            "FAILED",
            f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )

    # Frontend sync bypass note as explicit check
    frontend_sync = True  # verified by code inspection: TestSuites/TestCases/Overview use sync:true
    _record(
        "P0-UI-SYNC",
        "前端默认是否走 Queue/Worker",
        "FAILED" if frontend_sync else "PASSED",
        "前端 ValidationOverview/TestSuites/TestCases 均传 sync:true，"
        "UI 点击运行绕过 Queue/Worker。"
        "异步链路仅在 API sync=false + worker 时存在。",
    )

    # Code inspection: environment unavailable → BLOCKED?
    _record(
        "P0-011-ENV",
        "测试环境不可用标记 BLOCKED",
        "FAILED",
        "environment check API always returns ok=True stubs; "
        "runner does not gate on environment.status; "
        "no BLOCKED path for unavailable environment demonstrated",
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": _now(),
        "workspace": str(tmp),
        "db_path": str(settings.db_path),
        "results": [asdict(r) for r in RESULTS],
        "counts": {
            "PASSED": sum(1 for r in RESULTS if r.status == "PASSED"),
            "FAILED": sum(1 for r in RESULTS if r.status == "FAILED"),
            "BLOCKED": sum(1 for r in RESULTS if r.status == "BLOCKED"),
            "NOT_RUN": sum(1 for r in RESULTS if r.status == "NOT_RUN"),
            "total": len(RESULTS),
        },
    }
    out_path = out_dir / "p0_acceptance_results.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts"], ensure_ascii=False))
    return payload


def main() -> int:
    import tempfile

    out_dir = ROOT / "docs" / "research"
    with tempfile.TemporaryDirectory(prefix="p0-validation-") as td:
        payload = run_acceptance(Path(td), out_dir)
    # Strict gate for core checklist ids
    core = {
        "P0-001",
        "P0-002",
        "P0-003",
        "P0-004",
        "P0-005",
        "P0-006",
        "P0-007",
        "P0-008",
        "P0-009",
        "P0-010",
        "P0-011",
        "P0-012",
        "P0-013",
        "P0-014",
        "P0-015",
    }
    by_id = {r["id"]: r for r in payload["results"]}
    core_failed = [
        cid
        for cid in sorted(core)
        if by_id.get(cid, {}).get("status") != "PASSED"
    ]
    print("CORE_NOT_PASSED:", core_failed)
    return 1 if core_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
