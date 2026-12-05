"""Validation Runner: execute queued case runs with evidence + cancel/timeout support."""

from __future__ import annotations

import contextlib
import traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.validation.models import (
    CaseContext,
    CaseResult,
    TestRunRow,
    ValidationCancelled,
)
from issue_fix_bot.platform.validation.persistence import ValidationStore
from issue_fix_bot.platform.validation.registry import (
    ensure_builtin_cases_loaded,
    get_case_executor,
)
from issue_fix_bot.queue import QueueJob

DEFAULT_CASE_TIMEOUT_SEC = 120.0


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def evidence_root(repo_root: Path, run_id: str) -> Path:
    return (
        Path(repo_root).resolve()
        / ".issue-fix-bot"
        / "validation-evidence"
        / run_id
    )


def is_validation_job(payload: dict[str, Any] | None) -> bool:
    if not isinstance(payload, dict):
        return False
    return str(payload.get("source") or "") == "validation_runner"


def process_validation_job(
    job: QueueJob,
    *,
    repo_root: Path,
    store: PlatformStore | None = None,
) -> tuple[bool, str]:
    from issue_fix_bot.platform.bindings import open_platform_store

    payload = dict(job.client_payload or {})
    run_id = str(payload.get("validation_run_id") or "").strip()
    tenant_id_raw = payload.get("tenant_id")
    if not run_id or tenant_id_raw is None:
        return False, "validation_payload_invalid"
    tenant_id = int(tenant_id_raw)
    platform = store or open_platform_store(repo_root)
    if platform is None:
        return False, "platform_store_unavailable"
    try:
        run = execute_validation_run(
            platform, tenant_id=tenant_id, run_id=run_id, repo_root=repo_root
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    if run.status in {"PASSED", "CANCELLED"}:
        return True, f"validation {run.status.lower()}"
    return False, f"validation {run.status.lower()}"


def execute_validation_run(
    store: PlatformStore,
    *,
    tenant_id: int,
    run_id: str,
    repo_root: Path,
) -> TestRunRow:
    ensure_builtin_cases_loaded()
    vstore = ValidationStore(store)
    run = vstore.get_run(tenant_id=tenant_id, run_id=run_id)
    if run is None:
        raise ValueError("run_not_found")

    def _cancel_requested() -> bool:
        fresh = vstore.get_run(tenant_id=tenant_id, run_id=run_id)
        return bool(fresh and fresh.cancel_requested)

    if run.cancel_requested or run.status == "CANCELLED":
        return _finalize_cancelled_before_start(vstore, tenant_id=tenant_id, run=run)

    vstore.update_run(
        tenant_id=tenant_id,
        run_id=run_id,
        status="RUNNING",
        started_at=run.started_at or _now(),
        keep_started=True,
    )
    type_zh = {"CASE": "单用例", "SUITE": "套件", "E2E": "端到端"}.get(
        run.run_type, run.run_type
    )
    vstore.append_log(
        tenant_id=tenant_id,
        run_id=run_id,
        message=f"开始运行（类型：{type_zh}，版本：{run.commit_sha or '未知'}）",
    )

    root = evidence_root(repo_root, run_id)
    root.mkdir(parents=True, exist_ok=True)

    case_runs = vstore.list_case_runs(tenant_id=tenant_id, run_id=run_id)
    passed = failed = blocked = skipped = cancelled = timed_out = 0

    for case_run in case_runs:
        if case_run.status not in {"QUEUED", "RUNNING"}:
            # Already finalized (e.g. env blocked at enqueue time)
            if case_run.status == "PASSED":
                passed += 1
            elif case_run.status == "BLOCKED":
                blocked += 1
            elif case_run.status == "CANCELLED":
                cancelled += 1
            elif case_run.status == "TIMEOUT":
                timed_out += 1
            elif case_run.status == "SKIPPED":
                skipped += 1
            elif case_run.status == "FAILED":
                failed += 1
            continue

        if _cancel_requested():
            vstore.update_case_run(
                tenant_id=tenant_id,
                case_run_id=case_run.id,
                status="CANCELLED",
                finished_at=_now(),
                error_message="cancelled",
            )
            cancelled += 1
            vstore.append_log(
                tenant_id=tenant_id,
                run_id=run_id,
                case_run_id=case_run.id,
                level="WARN",
                message="因取消请求，跳过后续用例",
            )
            continue

        case = vstore.get_case(tenant_id=tenant_id, case_id=case_run.case_id)
        if case is None or not case.enabled:
            vstore.update_case_run(
                tenant_id=tenant_id,
                case_run_id=case_run.id,
                status="SKIPPED",
                finished_at=_now(),
                error_message="case_missing_or_disabled",
            )
            skipped += 1
            continue

        status, _result_payload, _error = _execute_one_case(
            vstore,
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run.id,
            case_key=case.key,
            executor_key=case.executor_key,
            config=case.config,
            repo_root=repo_root,
            evidence_dir=root / case.key,
            is_cancelled=_cancel_requested,
        )
        if status == "PASSED":
            passed += 1
        elif status == "BLOCKED":
            blocked += 1
        elif status == "CANCELLED":
            cancelled += 1
        elif status == "TIMEOUT":
            timed_out += 1
        elif status == "SKIPPED":
            skipped += 1
        else:
            failed += 1

    cancel = _cancel_requested()
    for case_run in vstore.list_case_runs(tenant_id=tenant_id, run_id=run_id):
        if case_run.status == "QUEUED" and cancel:
            vstore.update_case_run(
                tenant_id=tenant_id,
                case_run_id=case_run.id,
                status="CANCELLED",
                finished_at=_now(),
                error_message="cancelled",
            )
            cancelled += 1

    if cancel:
        final_status = "CANCELLED"
    elif timed_out and failed == 0:
        final_status = "TIMEOUT"
    elif failed or timed_out:
        final_status = "FAILED"
    elif blocked and passed == 0:
        final_status = "BLOCKED"
    else:
        final_status = "PASSED"

    summary = {
        "passed": passed,
        "failed": failed,
        "blocked": blocked,
        "skipped": skipped,
        "cancelled": cancelled,
        "timeout": timed_out,
        "total": len(case_runs),
    }
    status_zh = {
        "PASSED": "已通过",
        "FAILED": "未通过",
        "BLOCKED": "被阻塞",
        "CANCELLED": "已取消",
        "TIMEOUT": "已超时",
    }.get(final_status, final_status)
    vstore.append_log(
        tenant_id=tenant_id,
        run_id=run_id,
        level="INFO" if final_status == "PASSED" else "ERROR",
        message=(
            f"运行结束：{status_zh}（通过 {passed}，失败 {failed}，"
            f"阻塞 {blocked}，跳过 {skipped}，取消 {cancelled}，超时 {timed_out}）"
        ),
    )
    updated = vstore.update_run(
        tenant_id=tenant_id,
        run_id=run_id,
        status=final_status,
        finished_at=_now(),
        summary=summary,
        cancel_requested=cancel,
        keep_started=True,
    )
    assert updated is not None
    return updated


def _finalize_cancelled_before_start(
    vstore: ValidationStore, *, tenant_id: int, run: TestRunRow
) -> TestRunRow:
    cancelled = 0
    for case_run in vstore.list_case_runs(tenant_id=tenant_id, run_id=run.id):
        if case_run.status in {"QUEUED", "RUNNING"}:
            vstore.update_case_run(
                tenant_id=tenant_id,
                case_run_id=case_run.id,
                status="CANCELLED",
                finished_at=_now(),
                error_message="cancelled",
            )
            cancelled += 1
    summary = {
        **run.summary,
        "cancelled": cancelled or run.summary.get("cancelled") or True,
        "reason": "cancelled_before_start",
    }
    updated = vstore.update_run(
        tenant_id=tenant_id,
        run_id=run.id,
        status="CANCELLED",
        finished_at=_now(),
        cancel_requested=True,
        summary=summary,
        keep_started=True,
    )
    return updated or run


def _execute_one_case(
    vstore: ValidationStore,
    *,
    tenant_id: int,
    run_id: str,
    case_run_id: str,
    case_key: str,
    executor_key: str,
    config: dict[str, Any],
    repo_root: Path,
    evidence_dir: Path,
    is_cancelled: Callable[[], bool],
) -> tuple[str, dict[str, Any], str | None]:
    started = _now()
    vstore.update_case_run(
        tenant_id=tenant_id,
        case_run_id=case_run_id,
        status="RUNNING",
        started_at=started,
    )
    vstore.append_log(
        tenant_id=tenant_id,
        run_id=run_id,
        case_run_id=case_run_id,
        message=f"开始用例：{case_key}",
    )

    executor = get_case_executor(executor_key)
    if executor is None:
        msg = f"未注册执行器：{executor_key}"
        vstore.update_case_run(
            tenant_id=tenant_id,
            case_run_id=case_run_id,
            status="BLOCKED",
            finished_at=_now(),
            error_message=msg,
            result={"assertions": [], "blocked": True},
        )
        vstore.append_log(
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            level="ERROR",
            message=msg,
        )
        return "BLOCKED", {}, msg

    if is_cancelled():
        return _mark_case_cancelled(
            vstore,
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            case_key=case_key,
            started=started,
            message="用例开始前已取消",
        )

    evidence_dir.mkdir(parents=True, exist_ok=True)
    context = CaseContext(
        tenant_id=tenant_id,
        run_id=run_id,
        case_run_id=case_run_id,
        case_key=case_key,
        repo_root=repo_root,
        config=config,
        evidence_dir=evidence_dir,
        is_cancelled=is_cancelled,
    )

    timeout_sec = _case_timeout_sec(config)
    verified: CaseResult | None = None
    try:
        executor.prepare(context)
        raw = _run_with_timeout(
            lambda: executor.execute(context),
            timeout_sec=timeout_sec,
            is_cancelled=is_cancelled,
        )
        if is_cancelled():
            with contextlib.suppress(Exception):
                executor.cleanup(context)
            return _mark_case_cancelled(
                vstore,
                tenant_id=tenant_id,
                run_id=run_id,
                case_run_id=case_run_id,
                case_key=case_key,
                started=started,
                message="用例执行中被取消",
            )
        verified = executor.verify(context, raw)
        if not isinstance(verified, CaseResult):
            verified = CaseResult(
                ok=False,
                message="校验返回值不合法",
                error="invalid_verify_return",
            )
    except FuturesTimeout:
        with contextlib.suppress(Exception):
            executor.cleanup(context)
        return _mark_case_timeout(
            vstore,
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            case_key=case_key,
            started=started,
            evidence_dir=evidence_dir,
            timeout_sec=timeout_sec,
        )
    except ValidationCancelled:
        with contextlib.suppress(Exception):
            executor.cleanup(context)
        return _mark_case_cancelled(
            vstore,
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            case_key=case_key,
            started=started,
            message="用例协作点响应取消",
        )
    except Exception as exc:  # noqa: BLE001
        tb = traceback.format_exc()
        err_path = evidence_dir / "traceback.txt"
        err_path.write_text(tb, encoding="utf-8")
        vstore.add_evidence(
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            evidence_type="LOG",
            storage_path=str(err_path),
            metadata={"kind": "traceback"},
        )
        finished = _now()
        duration = _duration_ms(started, finished)
        msg = f"{type(exc).__name__}: {exc}"
        vstore.update_case_run(
            tenant_id=tenant_id,
            case_run_id=case_run_id,
            status="FAILED",
            finished_at=finished,
            duration_ms=duration,
            error_message=msg,
            result={"assertions": [], "exception": msg},
        )
        vstore.append_log(
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            level="ERROR",
            message=f"用例未通过：{case_key} — {msg}",
        )
        with contextlib.suppress(Exception):
            executor.cleanup(context)
        return "FAILED", {}, msg

    assert verified is not None
    try:
        executor.cleanup(context)
    except Exception as exc:  # noqa: BLE001
        vstore.append_log(
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            level="WARN",
            message=f"清理时出现警告：{type(exc).__name__}: {exc}",
        )

    # Never record PASSED/FAILED after a cancel request mid-flight.
    if is_cancelled():
        return _mark_case_cancelled(
            vstore,
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            case_key=case_key,
            started=started,
            message="用例结束后发现取消请求，结果作废",
        )

    for item in verified.evidence or []:
        vstore.add_evidence(
            tenant_id=tenant_id,
            run_id=run_id,
            case_run_id=case_run_id,
            evidence_type=str(item.get("evidence_type") or "LOG"),
            storage_path=item.get("storage_path"),
            metadata=item.get("metadata")
            if isinstance(item.get("metadata"), dict)
            else {},
        )

    finished = _now()
    duration = _duration_ms(started, finished)
    if verified.blocked:
        status = "BLOCKED"
    elif verified.ok:
        status = "PASSED"
    else:
        status = "FAILED"
    result_payload = {
        "assertions": verified.assertions,
        "message": verified.message,
        "blocked": verified.blocked,
    }
    vstore.update_case_run(
        tenant_id=tenant_id,
        case_run_id=case_run_id,
        status=status,
        finished_at=finished,
        duration_ms=duration,
        error_message=verified.error or (None if verified.ok else verified.message),
        result=result_payload,
    )
    case_status_zh = {
        "PASSED": "已通过",
        "FAILED": "未通过",
        "BLOCKED": "被阻塞",
    }.get(status, status)
    vstore.append_log(
        tenant_id=tenant_id,
        run_id=run_id,
        case_run_id=case_run_id,
        level="INFO" if status == "PASSED" else "ERROR",
        message=f"用例{case_status_zh}：{case_key} — {verified.message}",
    )
    return status, result_payload, verified.error


def _case_timeout_sec(config: dict[str, Any]) -> float:
    raw = config.get("timeout_sec", config.get("timeout_ms"))
    if raw is None:
        return DEFAULT_CASE_TIMEOUT_SEC
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_CASE_TIMEOUT_SEC
    if "timeout_ms" in config and "timeout_sec" not in config:
        value = value / 1000.0
    return max(0.1, value)


def _run_with_timeout(
    fn: Callable[[], Any],
    *,
    timeout_sec: float,
    is_cancelled: Callable[[], bool],
) -> Any:
    """Run fn in a worker thread; raise FuturesTimeout or ValidationCancelled.

    On timeout/cancel we shut down without waiting so a stuck sleep cannot block
    the runner from recording TIMEOUT/CANCELLED.
    """
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(fn)
    slice_sec = 0.2
    waited = 0.0
    try:
        while waited < timeout_sec:
            if is_cancelled():
                raise ValidationCancelled("cancelled")
            try:
                return future.result(timeout=min(slice_sec, timeout_sec - waited))
            except FuturesTimeout:
                waited += slice_sec
        try:
            return future.result(timeout=0.05)
        except FuturesTimeout:
            raise FuturesTimeout()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _mark_case_cancelled(
    vstore: ValidationStore,
    *,
    tenant_id: int,
    run_id: str,
    case_run_id: str,
    case_key: str,
    started: str,
    message: str,
) -> tuple[str, dict[str, Any], str | None]:
    finished = _now()
    vstore.update_case_run(
        tenant_id=tenant_id,
        case_run_id=case_run_id,
        status="CANCELLED",
        finished_at=finished,
        duration_ms=_duration_ms(started, finished),
        error_message="cancelled",
        result={"assertions": [], "cancelled": True, "message": message},
    )
    vstore.append_log(
        tenant_id=tenant_id,
        run_id=run_id,
        case_run_id=case_run_id,
        level="WARN",
        message=f"用例已取消：{case_key} — {message}",
    )
    return "CANCELLED", {"cancelled": True}, "cancelled"


def _mark_case_timeout(
    vstore: ValidationStore,
    *,
    tenant_id: int,
    run_id: str,
    case_run_id: str,
    case_key: str,
    started: str,
    evidence_dir: Path,
    timeout_sec: float,
) -> tuple[str, dict[str, Any], str | None]:
    finished = _now()
    msg = f"用例超时（>{timeout_sec:g}s）"
    note_path = evidence_dir / "timeout.txt"
    note_path.parent.mkdir(parents=True, exist_ok=True)
    note_path.write_text(msg, encoding="utf-8")
    vstore.add_evidence(
        tenant_id=tenant_id,
        run_id=run_id,
        case_run_id=case_run_id,
        evidence_type="LOG",
        storage_path=str(note_path),
        metadata={"kind": "timeout", "timeout_sec": timeout_sec},
    )
    vstore.update_case_run(
        tenant_id=tenant_id,
        case_run_id=case_run_id,
        status="TIMEOUT",
        finished_at=finished,
        duration_ms=_duration_ms(started, finished),
        error_message=msg,
        result={"assertions": [], "timeout": True, "timeout_sec": timeout_sec},
    )
    vstore.append_log(
        tenant_id=tenant_id,
        run_id=run_id,
        case_run_id=case_run_id,
        level="ERROR",
        message=f"用例已超时：{case_key} — {msg}",
    )
    return "TIMEOUT", {"timeout": True}, msg


def _duration_ms(started: str, finished: str) -> int:
    try:
        a = datetime.fromisoformat(started.replace("Z", "+00:00"))
        b = datetime.fromisoformat(finished.replace("Z", "+00:00"))
        return max(0, int((b - a).total_seconds() * 1000))
    except ValueError:
        return 0
