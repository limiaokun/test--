"""SQLite persistence for Validation Center."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.platform.validation.models import (
    TestCaseRow,
    TestCaseRunRow,
    TestEnvironmentRow,
    TestEvidenceRow,
    TestRunLogRow,
    TestRunRow,
    TestSuiteRow,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _json_loads(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _suite_from_row(row: Any) -> TestSuiteRow:
    return TestSuiteRow(
        id=row["id"],
        tenant_id=int(row["tenant_id"]),
        name=row["name"],
        key=row["key"],
        description=row["description"],
        category=row["category"],
        enabled=bool(row["enabled"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _case_from_row(row: Any) -> TestCaseRow:
    return TestCaseRow(
        id=row["id"],
        tenant_id=int(row["tenant_id"]),
        suite_id=row["suite_id"],
        key=row["key"],
        name=row["name"],
        description=row["description"],
        test_type=row["test_type"],
        priority=row["priority"],
        executor_key=row["executor_key"],
        config=_json_loads(row["config_json"]),
        required=bool(row["required"]),
        enabled=bool(row["enabled"]),
        sort_order=int(row["sort_order"] or 0),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _env_from_row(row: Any) -> TestEnvironmentRow:
    return TestEnvironmentRow(
        id=row["id"],
        tenant_id=int(row["tenant_id"]),
        name=row["name"],
        environment_type=row["environment_type"],
        config=_json_loads(row["config_json"]),
        credential_ref=row["credential_ref"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _run_from_row(row: Any) -> TestRunRow:
    return TestRunRow(
        id=row["id"],
        tenant_id=int(row["tenant_id"]),
        run_type=row["run_type"],
        status=row["status"],
        suite_id=row["suite_id"],
        case_id=row["case_id"],
        environment_id=row["environment_id"],
        commit_sha=row["commit_sha"],
        queue_job_id=row["queue_job_id"],
        cancel_requested=bool(row["cancel_requested"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        triggered_by=row["triggered_by"],
        summary=_json_loads(row["summary_json"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _case_run_from_row(row: Any) -> TestCaseRunRow:
    return TestCaseRunRow(
        id=row["id"],
        tenant_id=int(row["tenant_id"]),
        run_id=row["run_id"],
        case_id=row["case_id"],
        status=row["status"],
        attempt=int(row["attempt"] or 1),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        duration_ms=row["duration_ms"],
        result=_json_loads(row["result_json"]),
        error_message=row["error_message"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _evidence_from_row(row: Any) -> TestEvidenceRow:
    return TestEvidenceRow(
        id=row["id"],
        tenant_id=int(row["tenant_id"]),
        run_id=row["run_id"],
        case_run_id=row["case_run_id"],
        evidence_type=row["evidence_type"],
        storage_path=row["storage_path"],
        metadata=_json_loads(row["metadata_json"]),
        checksum=row["checksum"],
        created_at=row["created_at"],
    )


def _log_from_row(row: Any) -> TestRunLogRow:
    return TestRunLogRow(
        id=int(row["id"]),
        tenant_id=int(row["tenant_id"]),
        run_id=row["run_id"],
        case_run_id=row["case_run_id"],
        level=row["level"],
        message=row["message"],
        created_at=row["created_at"],
    )


class ValidationStore:
    def __init__(self, store: PlatformStore) -> None:
        self.store = store
        self.db = store.db

    def ensure_builtins(self, tenant_id: int) -> None:
        from issue_fix_bot.platform.validation.builtin_suites.demo import DEMO_SUITE
        from issue_fix_bot.platform.validation.builtin_suites.smoke import SMOKE_SUITE
        from issue_fix_bot.platform.validation.registry import ensure_builtin_cases_loaded

        ensure_builtin_cases_loaded()
        self.upsert_suite_definition(tenant_id=tenant_id, spec=SMOKE_SUITE)
        self.upsert_suite_definition(tenant_id=tenant_id, spec=DEMO_SUITE)
        self.ensure_default_environment(tenant_id=tenant_id)

    def ensure_default_environment(self, tenant_id: int) -> TestEnvironmentRow:
        existing = self.list_environments(tenant_id)
        for env in existing:
            if env.name == "local-dev":
                return env
        return self.create_environment(
            tenant_id=tenant_id,
            name="local-dev",
            environment_type="LOCAL",
            config={"label": "Local development validation"},
            status="AVAILABLE",
        )

    def upsert_suite_definition(
        self, *, tenant_id: int, spec: dict[str, Any]
    ) -> TestSuiteRow:
        key = str(spec["key"]).strip()
        now = _utc_now()
        with self.db.connect() as conn:
            suite_id = f"suite_{secrets.token_hex(8)}"
            conn.execute(
                "INSERT INTO test_suites "
                "(id, tenant_id, name, key, description, category, enabled, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?) "
                "ON CONFLICT(tenant_id, key) DO UPDATE SET "
                "name=excluded.name, description=excluded.description, "
                "category=excluded.category, enabled=1, updated_at=excluded.updated_at",
                (
                    suite_id,
                    tenant_id,
                    spec["name"],
                    key,
                    spec.get("description"),
                    spec.get("category") or "general",
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM test_suites WHERE tenant_id=? AND key=?",
                (tenant_id, key),
            ).fetchone()
            suite_id = row["id"]
            for idx, case in enumerate(spec.get("cases") or []):
                case_key = str(case["key"]).strip()
                config_json = json.dumps(case.get("config") or {}, ensure_ascii=False)
                case_id = f"tcase_{secrets.token_hex(8)}"
                conn.execute(
                    "INSERT INTO test_cases "
                    "(id, tenant_id, suite_id, key, name, description, test_type, "
                    "priority, executor_key, config_json, required, enabled, "
                    "sort_order, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?) "
                    "ON CONFLICT(tenant_id, key) DO UPDATE SET "
                    "suite_id=excluded.suite_id, name=excluded.name, "
                    "description=excluded.description, test_type=excluded.test_type, "
                    "priority=excluded.priority, executor_key=excluded.executor_key, "
                    "config_json=excluded.config_json, required=excluded.required, "
                    "enabled=1, sort_order=excluded.sort_order, "
                    "updated_at=excluded.updated_at",
                    (
                        case_id,
                        tenant_id,
                        suite_id,
                        case_key,
                        case["name"],
                        case.get("description"),
                        case.get("test_type") or "integration",
                        case.get("priority") or "P1",
                        case["executor_key"],
                        config_json,
                        1 if case.get("required", True) else 0,
                        int(case.get("sort_order", idx)),
                        now,
                        now,
                    ),
                )
            conn.commit()
            suite_row = conn.execute(
                "SELECT * FROM test_suites WHERE id=?", (suite_id,)
            ).fetchone()
        return _suite_from_row(suite_row)

    def list_suites(self, tenant_id: int, *, category: str | None = None) -> list[TestSuiteRow]:
        sql = "SELECT * FROM test_suites WHERE tenant_id=?"
        params: list[Any] = [tenant_id]
        if category:
            sql += " AND category=?"
            params.append(category)
        sql += " ORDER BY category, name"
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_suite_from_row(r) for r in rows]

    def get_suite(self, *, tenant_id: int, suite_id: str) -> TestSuiteRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_suites WHERE id=? AND tenant_id=?",
                (suite_id, tenant_id),
            ).fetchone()
        return None if row is None else _suite_from_row(row)

    def get_suite_by_key(self, *, tenant_id: int, key: str) -> TestSuiteRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_suites WHERE tenant_id=? AND key=?",
                (tenant_id, key),
            ).fetchone()
        return None if row is None else _suite_from_row(row)

    def list_cases(
        self,
        tenant_id: int,
        *,
        suite_id: str | None = None,
        enabled_only: bool = False,
    ) -> list[TestCaseRow]:
        sql = "SELECT * FROM test_cases WHERE tenant_id=?"
        params: list[Any] = [tenant_id]
        if suite_id:
            sql += " AND suite_id=?"
            params.append(suite_id)
        if enabled_only:
            sql += " AND enabled=1"
        sql += " ORDER BY sort_order, key"
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_case_from_row(r) for r in rows]

    def get_case(self, *, tenant_id: int, case_id: str) -> TestCaseRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_cases WHERE id=? AND tenant_id=?",
                (case_id, tenant_id),
            ).fetchone()
        return None if row is None else _case_from_row(row)

    def get_case_by_key(self, *, tenant_id: int, key: str) -> TestCaseRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_cases WHERE tenant_id=? AND key=?",
                (tenant_id, key),
            ).fetchone()
        return None if row is None else _case_from_row(row)

    def create_environment(
        self,
        *,
        tenant_id: int,
        name: str,
        environment_type: str = "LOCAL",
        config: dict[str, Any] | None = None,
        credential_ref: str | None = None,
        status: str = "AVAILABLE",
    ) -> TestEnvironmentRow:
        now = _utc_now()
        env_id = f"tenv_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO test_environments "
                "(id, tenant_id, name, environment_type, config_json, credential_ref, "
                "status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    env_id,
                    tenant_id,
                    name,
                    environment_type,
                    json.dumps(config or {}, ensure_ascii=False),
                    credential_ref,
                    status,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM test_environments WHERE id=?", (env_id,)
            ).fetchone()
        return _env_from_row(row)

    def list_environments(self, tenant_id: int) -> list[TestEnvironmentRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM test_environments WHERE tenant_id=? ORDER BY name",
                (tenant_id,),
            ).fetchall()
        return [_env_from_row(r) for r in rows]

    def get_environment(
        self, *, tenant_id: int, environment_id: str
    ) -> TestEnvironmentRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_environments WHERE id=? AND tenant_id=?",
                (environment_id, tenant_id),
            ).fetchone()
        return None if row is None else _env_from_row(row)

    def update_environment_status(
        self,
        *,
        tenant_id: int,
        environment_id: str,
        status: str,
        config: dict[str, Any] | None = None,
    ) -> TestEnvironmentRow | None:
        now = _utc_now()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_environments WHERE id=? AND tenant_id=?",
                (environment_id, tenant_id),
            ).fetchone()
            if row is None:
                return None
            cfg = (
                json.dumps(config, ensure_ascii=False)
                if config is not None
                else row["config_json"]
            )
            conn.execute(
                "UPDATE test_environments SET status=?, config_json=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (status, cfg, now, environment_id, tenant_id),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM test_environments WHERE id=?", (environment_id,)
            ).fetchone()
        return _env_from_row(row)

    def find_active_run(
        self,
        *,
        tenant_id: int,
        run_type: str,
        suite_id: str | None = None,
        case_id: str | None = None,
    ) -> TestRunRow | None:
        sql = (
            "SELECT * FROM test_runs WHERE tenant_id=? AND run_type=? "
            "AND status IN ('QUEUED','RUNNING')"
        )
        params: list[Any] = [tenant_id, run_type]
        if run_type == "SUITE" and suite_id:
            sql += " AND suite_id=?"
            params.append(suite_id)
        if run_type == "CASE" and case_id:
            sql += " AND case_id=?"
            params.append(case_id)
        sql += " ORDER BY created_at DESC LIMIT 1"
        with self.db.connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return None if row is None else _run_from_row(row)

    def create_run(
        self,
        *,
        tenant_id: int,
        run_type: str,
        suite_id: str | None = None,
        case_id: str | None = None,
        environment_id: str | None = None,
        commit_sha: str | None = None,
        triggered_by: str | None = None,
        queue_job_id: str | None = None,
    ) -> TestRunRow:
        now = _utc_now()
        run_id = f"trun_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO test_runs "
                "(id, tenant_id, run_type, status, suite_id, case_id, environment_id, "
                "commit_sha, queue_job_id, cancel_requested, started_at, finished_at, "
                "triggered_by, summary_json, created_at, updated_at) "
                "VALUES (?, ?, ?, 'QUEUED', ?, ?, ?, ?, ?, 0, NULL, NULL, ?, '{}', ?, ?)",
                (
                    run_id,
                    tenant_id,
                    run_type,
                    suite_id,
                    case_id,
                    environment_id,
                    commit_sha,
                    queue_job_id,
                    triggered_by,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM test_runs WHERE id=?", (run_id,)
            ).fetchone()
        return _run_from_row(row)

    def get_run(self, *, tenant_id: int, run_id: str) -> TestRunRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_runs WHERE id=? AND tenant_id=?",
                (run_id, tenant_id),
            ).fetchone()
        return None if row is None else _run_from_row(row)

    def list_runs(
        self,
        tenant_id: int,
        *,
        status: str | None = None,
        run_type: str | None = None,
        limit: int = 50,
    ) -> list[TestRunRow]:
        limit = max(1, min(int(limit), 200))
        sql = "SELECT * FROM test_runs WHERE tenant_id=?"
        params: list[Any] = [tenant_id]
        if status:
            sql += " AND status=?"
            params.append(status)
        if run_type:
            sql += " AND run_type=?"
            params.append(run_type)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_run_from_row(r) for r in rows]

    def update_run(
        self,
        *,
        tenant_id: int,
        run_id: str,
        status: str | None = None,
        queue_job_id: str | None = None,
        cancel_requested: bool | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
        summary: dict[str, Any] | None = None,
        keep_started: bool = False,
    ) -> TestRunRow | None:
        existing = self.get_run(tenant_id=tenant_id, run_id=run_id)
        if existing is None:
            return None
        now = _utc_now()
        next_status = status if status is not None else existing.status
        next_job = queue_job_id if queue_job_id is not None else existing.queue_job_id
        next_cancel = (
            int(cancel_requested)
            if cancel_requested is not None
            else int(existing.cancel_requested)
        )
        next_started = started_at
        if next_started is None and keep_started:
            next_started = existing.started_at
        if next_started is None and status == "RUNNING" and not existing.started_at:
            next_started = now
        if next_started is None:
            next_started = existing.started_at
        next_finished = finished_at if finished_at is not None else existing.finished_at
        next_summary = (
            summary if summary is not None else existing.summary
        )
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE test_runs SET status=?, queue_job_id=?, cancel_requested=?, "
                "started_at=?, finished_at=?, summary_json=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (
                    next_status,
                    next_job,
                    next_cancel,
                    next_started,
                    next_finished,
                    json.dumps(next_summary, ensure_ascii=False),
                    now,
                    run_id,
                    tenant_id,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM test_runs WHERE id=?", (run_id,)
            ).fetchone()
        return None if row is None else _run_from_row(row)

    def create_case_run(
        self,
        *,
        tenant_id: int,
        run_id: str,
        case_id: str,
        attempt: int = 1,
        status: str = "QUEUED",
    ) -> TestCaseRunRow:
        now = _utc_now()
        case_run_id = f"tcr_{secrets.token_hex(8)}"
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO test_case_runs "
                "(id, tenant_id, run_id, case_id, status, attempt, started_at, "
                "finished_at, duration_ms, result_json, error_message, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, '{}', NULL, ?, ?)",
                (case_run_id, tenant_id, run_id, case_id, status, attempt, now, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM test_case_runs WHERE id=?", (case_run_id,)
            ).fetchone()
        return _case_run_from_row(row)

    def update_case_run(
        self,
        *,
        tenant_id: int,
        case_run_id: str,
        status: str | None = None,
        started_at: str | None = None,
        finished_at: str | None = None,
        duration_ms: int | None = None,
        result: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> TestCaseRunRow | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_case_runs WHERE id=? AND tenant_id=?",
                (case_run_id, tenant_id),
            ).fetchone()
            if row is None:
                return None
            existing = _case_run_from_row(row)
            now = _utc_now()
            conn.execute(
                "UPDATE test_case_runs SET status=?, started_at=?, finished_at=?, "
                "duration_ms=?, result_json=?, error_message=?, updated_at=? "
                "WHERE id=? AND tenant_id=?",
                (
                    status if status is not None else existing.status,
                    started_at if started_at is not None else existing.started_at,
                    finished_at if finished_at is not None else existing.finished_at,
                    duration_ms if duration_ms is not None else existing.duration_ms,
                    json.dumps(
                        result if result is not None else existing.result,
                        ensure_ascii=False,
                    ),
                    error_message
                    if error_message is not None
                    else existing.error_message,
                    now,
                    case_run_id,
                    tenant_id,
                ),
            )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM test_case_runs WHERE id=?", (case_run_id,)
            ).fetchone()
        return None if updated is None else _case_run_from_row(updated)

    def list_case_runs(
        self, *, tenant_id: int, run_id: str
    ) -> list[TestCaseRunRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM test_case_runs WHERE tenant_id=? AND run_id=? "
                "ORDER BY created_at ASC",
                (tenant_id, run_id),
            ).fetchall()
        return [_case_run_from_row(r) for r in rows]

    def list_case_history(
        self, *, tenant_id: int, case_id: str, limit: int = 20
    ) -> list[TestCaseRunRow]:
        limit = max(1, min(int(limit), 100))
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM test_case_runs WHERE tenant_id=? AND case_id=? "
                "ORDER BY created_at DESC LIMIT ?",
                (tenant_id, case_id, limit),
            ).fetchall()
        return [_case_run_from_row(r) for r in rows]

    def append_log(
        self,
        *,
        tenant_id: int,
        run_id: str,
        message: str,
        level: str = "INFO",
        case_run_id: str | None = None,
    ) -> TestRunLogRow:
        now = _utc_now()
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO test_run_logs "
                "(tenant_id, run_id, case_run_id, level, message, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (tenant_id, run_id, case_run_id, level, message, now),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM test_run_logs WHERE id=?", (cur.lastrowid,)
            ).fetchone()
        return _log_from_row(row)

    def list_logs(
        self,
        *,
        tenant_id: int,
        run_id: str,
        after_id: int = 0,
        limit: int = 500,
    ) -> list[TestRunLogRow]:
        limit = max(1, min(int(limit), 2000))
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM test_run_logs WHERE tenant_id=? AND run_id=? "
                "AND id>? ORDER BY id ASC LIMIT ?",
                (tenant_id, run_id, after_id, limit),
            ).fetchall()
        return [_log_from_row(r) for r in rows]

    def add_evidence(
        self,
        *,
        tenant_id: int,
        run_id: str,
        evidence_type: str,
        case_run_id: str | None = None,
        storage_path: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> TestEvidenceRow:
        now = _utc_now()
        evidence_id = f"tev_{secrets.token_hex(8)}"
        checksum = None
        if storage_path:
            path = Path(storage_path)
            if path.is_file():
                checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO test_evidence "
                "(id, tenant_id, run_id, case_run_id, evidence_type, storage_path, "
                "metadata_json, checksum, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    evidence_id,
                    tenant_id,
                    run_id,
                    case_run_id,
                    evidence_type,
                    storage_path,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    checksum,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM test_evidence WHERE id=?", (evidence_id,)
            ).fetchone()
        return _evidence_from_row(row)

    def list_evidence(
        self, *, tenant_id: int, run_id: str
    ) -> list[TestEvidenceRow]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM test_evidence WHERE tenant_id=? AND run_id=? "
                "ORDER BY created_at ASC",
                (tenant_id, run_id),
            ).fetchall()
        return [_evidence_from_row(r) for r in rows]

    def overview(self, tenant_id: int) -> dict[str, Any]:
        suites = self.list_suites(tenant_id)
        cases = self.list_cases(tenant_id, enabled_only=True)
        runs = self.list_runs(tenant_id, limit=20)
        running = sum(1 for r in runs if r.status in {"QUEUED", "RUNNING"})
        recent_finished = [
            r for r in runs if r.status in {"PASSED", "FAILED", "BLOCKED", "CANCELLED", "TIMEOUT"}
        ][:20]
        passed = sum(1 for r in recent_finished if r.status == "PASSED")
        failed_runs = sum(1 for r in recent_finished if r.status == "FAILED")
        recent_pass_rate = (
            round(100.0 * passed / len(recent_finished), 1) if recent_finished else None
        )
        modules: list[dict[str, Any]] = []
        for suite in suites:
            suite_cases = [c for c in cases if c.suite_id == suite.id]
            suite_runs = [r for r in runs if r.suite_id == suite.id]
            latest = suite_runs[0] if suite_runs else None
            status = "NOT_RUN"
            if latest:
                status = latest.status if latest.status not in {"QUEUED"} else "RUNNING"
                if latest.status == "QUEUED":
                    status = "RUNNING"
            summary = latest.summary if latest else {}
            modules.append(
                {
                    "key": suite.key,
                    "name": suite.name,
                    "category": suite.category,
                    "suite_id": suite.id,
                    "total": len(suite_cases),
                    "passed": int(summary.get("passed") or 0) if latest else 0,
                    "failed": int(summary.get("failed") or 0) if latest else 0,
                    "blocked": int(summary.get("blocked") or 0) if latest else 0,
                    "status": status,
                    "last_run_id": latest.id if latest else None,
                    "last_run_at": latest.created_at if latest else None,
                }
            )
        return {
            "total_cases": len(cases),
            "enabled_cases": len(cases),
            "running_runs": running,
            "recent_pass_rate": recent_pass_rate,
            "recent_window": "last_20_finished_runs",
            "recent_failed_runs": failed_runs,
            "modules": modules,
            "recent_runs": [
                {
                    "id": r.id,
                    "run_type": r.run_type,
                    "status": r.status,
                    "suite_id": r.suite_id,
                    "created_at": r.created_at,
                    "commit_sha": r.commit_sha,
                }
                for r in runs[:10]
            ],
        }
