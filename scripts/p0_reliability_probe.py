"""P0 reliability probes: non-cooperative cancel side-effects + concurrent idempotency.

Read-only against product behavior (registers temporary executors only).
Writes docs/research/p0_reliability_probe_results.json
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class ProbeResult:
    id: str
    status: str  # PASSED | FAILED | BLOCKED | NOT_RUN
    detail: dict[str, Any]


def _tmp_settings(tmp: Path):
    from issue_fix_bot.platform.config import load_platform_settings
    from issue_fix_bot.platform.db import PlatformDB, default_db_path
    from issue_fix_bot.platform.store import PlatformStore

    github = tmp / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\n"
        "queue_enabled: true\n"
        "queue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def probe_noncooperative_cancel(tmp: Path) -> ProbeResult:
    """Hard sleep that writes a side-effect file AFTER sleep, without check_cancelled."""
    from issue_fix_bot.platform.validation.models import CaseContext, CaseResult
    from issue_fix_bot.platform.validation.persistence import ValidationStore
    from issue_fix_bot.platform.validation.registry import register_case
    from issue_fix_bot.platform.validation.run_manager import (
        create_and_enqueue_run,
        request_cancel,
    )
    from issue_fix_bot.platform.validation.runner import execute_validation_run

    side_effect = tmp / "side_effect_after_sleep.txt"
    if side_effect.exists():
        side_effect.unlink()

    class HardSleepSideEffect:
        key = "TC-PROBE-HARD-SLEEP"

        def prepare(self, context: CaseContext) -> None:
            return None

        def execute(self, context: CaseContext) -> dict[str, Any]:
            # Non-cooperative: no check_cancelled during sleep.
            time.sleep(3.0)
            # Post-cancel side effect if thread still runs after run is CANCELLED.
            Path(context.evidence_dir).mkdir(parents=True, exist_ok=True)
            marker = Path(context.evidence_dir) / "late_side_effect.txt"
            marker.write_text("still-running-after-cancel-window", encoding="utf-8")
            side_effect.write_text(str(marker), encoding="utf-8")
            return {"slept": 3.0, "marker": str(marker)}

        def verify(self, context: CaseContext, result: Any) -> CaseResult:
            return CaseResult(ok=True, message="should not reach if cancelled early")

        def cleanup(self, context: CaseContext) -> None:
            # Record cleanup timing relative to side effect
            stamp = Path(context.evidence_dir) / "cleanup_called.txt"
            stamp.write_text(f"cleanup_at={time.time()}", encoding="utf-8")

    register_case(HardSleepSideEffect())

    _settings, store, _env = _tmp_settings(tmp)
    user = store.upsert_user_from_github(
        {"id": 99, "login": "probe", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)

    # Inject temporary case into smoke suite definition storage
    suite = vstore.get_suite_by_key(tenant_id=tenant.id, key="smoke")
    assert suite is not None
    now_case = {
        "key": "TC-PROBE-HARD-SLEEP",
        "name": "探针·硬睡眠副作用",
        "description": "reliability probe only",
        "test_type": "unit",
        "priority": "P0",
        "executor_key": "TC-PROBE-HARD-SLEEP",
        "config": {"timeout_sec": 30},
        "required": False,
        "sort_order": 99,
    }
    vstore.upsert_suite_definition(
        tenant_id=tenant.id,
        spec={
            "key": "smoke",
            "name": suite.name,
            "description": suite.description,
            "category": suite.category,
            "cases": [
                # keep existing by re-upsert via ensure + append this case only
                now_case,
            ],
        },
    )
    # Re-ensure smoke cases then add probe case again via direct insert path
    vstore.ensure_builtins(tenant.id)
    vstore.upsert_suite_definition(
        tenant_id=tenant.id,
        spec={
            "key": "probe_hard",
            "name": "可靠性探针套件",
            "description": "临时",
            "category": "infrastructure",
            "cases": [now_case],
        },
    )
    case = vstore.get_case_by_key(tenant_id=tenant.id, key="TC-PROBE-HARD-SLEEP")
    assert case is not None

    run = create_and_enqueue_run(
        store,
        tenant_id=tenant.id,
        repo_root=tmp,
        run_type="CASE",
        case_id=case.id,
        sync=False,
        force_new=True,
    )

    holder: dict[str, Any] = {}
    done = threading.Event()

    def worker() -> None:
        try:
            holder["result"] = execute_validation_run(
                store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp
            )
        except Exception as exc:  # noqa: BLE001
            holder["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            done.set()

    t0 = time.time()
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()

    # Wait until RUNNING
    deadline = time.time() + 5
    while time.time() < deadline:
        fresh = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
        if fresh and fresh.status == "RUNNING":
            break
        time.sleep(0.05)

    cancelled = request_cancel(
        store, tenant_id=tenant.id, run_id=run.id, repo_root=tmp
    )
    cancel_api_status = cancelled.status
    cancel_requested = cancelled.cancel_requested

    assert done.wait(timeout=15)
    runner_elapsed = time.time() - t0
    final = vstore.get_run(tenant_id=tenant.id, run_id=run.id)
    case_runs = vstore.list_case_runs(tenant_id=tenant.id, run_id=run.id)
    assert final is not None

    # Give background thread time to finish sleep + write side effect if any
    time.sleep(3.5)
    side_effect_exists = side_effect.exists()
    late_markers = list(tmp.glob("**/*late_side_effect.txt"))
    cleanup_markers = list(
        (tmp / ".issue-fix-bot" / "validation-evidence" / run.id).glob(
            "**/cleanup_called.txt"
        )
        if (tmp / ".issue-fix-bot" / "validation-evidence" / run.id).exists()
        else []
    )

    # Pass criteria for P0 status honesty:
    # - final status CANCELLED, case not PASSED
    # Fail criteria for hard-kill / no side-effects:
    # - side effect after cancel means thread continued
    status_ok = final.status == "CANCELLED" and case_runs[0].status == "CANCELLED"
    no_passed = int(final.summary.get("passed") or 0) == 0
    thread_residual = side_effect_exists or bool(late_markers)

    if status_ok and no_passed and not thread_residual:
        status = "PASSED"
    elif status_ok and no_passed and thread_residual:
        # Status honest but thread not killed — reliability gap
        status = "FAILED"
    else:
        status = "FAILED"

    return ProbeResult(
        id="REL-CANCEL-NONCOOP",
        status=status,
        detail={
            "cancel_api_status": cancel_api_status,
            "cancel_requested": cancel_requested,
            "final_run_status": final.status,
            "case_status": case_runs[0].status if case_runs else None,
            "summary": final.summary,
            "runner_elapsed_sec": round(runner_elapsed, 3),
            "side_effect_file_exists": side_effect_exists,
            "late_marker_paths": [str(p) for p in late_markers],
            "cleanup_markers": [str(p) for p in cleanup_markers],
            "thread_continued_after_cancel_marker": thread_residual,
            "interpretation": (
                "DB 状态诚实（CANCELLED / passed=0），但后台线程在标记取消后仍写出副作用"
                if thread_residual and status_ok
                else (
                    "状态或结果不正确"
                    if not status_ok
                    else "无观察到取消后副作用"
                )
            ),
            "code_refs": [
                "issue_fix_bot/platform/validation/runner.py:_run_with_timeout",
                "issue_fix_bot/platform/validation/runner.py:_execute_one_case",
                "ThreadPoolExecutor.shutdown(wait=False, cancel_futures=True)",
            ],
        },
    )


def probe_concurrent_idempotency(tmp: Path) -> ProbeResult:
    from issue_fix_bot.platform.validation.persistence import ValidationStore
    from issue_fix_bot.platform.validation.run_manager import create_and_enqueue_run

    _settings, store, _env = _tmp_settings(tmp)
    user = store.upsert_user_from_github(
        {"id": 100, "login": "probe2", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    vstore = ValidationStore(store)
    vstore.ensure_builtins(tenant.id)
    suite = vstore.get_suite_by_key(tenant_id=tenant.id, key="smoke")
    assert suite is not None

    barrier = threading.Barrier(10)
    results: list[str] = []
    errors: list[str] = []

    def one(_i: int) -> str:
        barrier.wait(timeout=10)
        run = create_and_enqueue_run(
            store,
            tenant_id=tenant.id,
            repo_root=tmp,
            run_type="SUITE",
            suite_id=suite.id,
            triggered_by="probe",
            sync=False,
            force_new=False,
        )
        return run.id

    with ThreadPoolExecutor(max_workers=10) as pool:
        futs = [pool.submit(one, i) for i in range(10)]
        for fut in as_completed(futs):
            try:
                results.append(fut.result())
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{type(exc).__name__}: {exc}")

    unique_ids = sorted(set(results))
    # Count QUEUED/RUNNING runs for this suite
    with store.db.connect() as conn:
        rows = conn.execute(
            "SELECT id, status FROM test_runs WHERE tenant_id=? AND suite_id=? "
            "AND run_type='SUITE' AND status IN ('QUEUED','RUNNING')",
            (tenant.id, suite.id),
        ).fetchall()
    active_ids = [r[0] for r in rows]
    with store.db.connect() as conn:
        all_suite_runs = conn.execute(
            "SELECT id, status FROM test_runs WHERE tenant_id=? AND suite_id=? "
            "AND run_type='SUITE' ORDER BY created_at",
            (tenant.id, suite.id),
        ).fetchall()
    conn_count = len(all_suite_runs)

    same_id = len(unique_ids) == 1 and len(results) == 10
    one_active = len(active_ids) == 1
    # Strict: only one run row created for this burst (all 10 map to it)
    only_one_row = conn_count == 1

    if same_id and one_active and only_one_row and not errors:
        status = "PASSED"
    else:
        status = "FAILED"

    return ProbeResult(
        id="REL-IDEMPOTENCY-CONCURRENT-10",
        status=status,
        detail={
            "returned_ids": results,
            "unique_returned_ids": unique_ids,
            "unique_count": len(unique_ids),
            "active_run_ids": active_ids,
            "active_count": len(active_ids),
            "suite_run_rows": [
                {"id": r[0], "status": r[1]} for r in (all_suite_runs or [])
            ],
            "suite_run_row_count": conn_count,
            "errors": errors,
            "code_refs": [
                "issue_fix_bot/platform/validation/run_manager.py:create_and_enqueue_run",
                "issue_fix_bot/platform/validation/persistence.py:find_active_run",
                "issue_fix_bot/platform/db.py:test_runs (no partial unique on active scope)",
            ],
            "interpretation": (
                "10 并发均复用同一 run，且库中仅 1 条"
                if status == "PASSED"
                else "存在竞态：check-then-insert 非原子，可能创建多个 QUEUED/RUNNING"
            ),
        },
    )


def main() -> None:
    import shutil
    import tempfile

    out: dict[str, Any] = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "probes": [],
    }
    d1 = Path(tempfile.mkdtemp(prefix="p0-rel-cancel-"))
    d2 = Path(tempfile.mkdtemp(prefix="p0-rel-idem-"))
    try:
        r1 = probe_noncooperative_cancel(d1)
        out["probes"].append(asdict(r1))
        r2 = probe_concurrent_idempotency(d2)
        out["probes"].append(asdict(r2))
    finally:
        for d in (d1, d2):
            shutil.rmtree(d, ignore_errors=True)

    out_path = ROOT / "docs" / "research" / "p0_reliability_probe_results.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
