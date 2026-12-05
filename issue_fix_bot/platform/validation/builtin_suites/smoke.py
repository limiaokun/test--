"""P0 smoke suite: proves Validation Center can run, assert, log, and store evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from issue_fix_bot.platform.validation.models import CaseContext, CaseResult
from issue_fix_bot.platform.validation.registry import register_case


class _SmokePassCase:
    key = "TC-SMOKE-001"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        return {"sum": 1 + 1}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        value = int((result or {}).get("sum", -1))
        ok = value == 2
        return CaseResult(
            ok=ok,
            assertions=[
                {
                    "name": "arithmetic_identity",
                    "expected": 2,
                    "actual": value,
                    "passed": ok,
                }
            ],
            message="基础计算正确" if ok else "基础计算不符合预期",
        )

    def cleanup(self, context: CaseContext) -> None:
        return None


class _SmokeEvidenceCase:
    key = "TC-SMOKE-002"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        evidence_dir = Path(context.evidence_dir)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        path = evidence_dir / "smoke-marker.txt"
        path.write_text(
            f"run={context.run_id}\ncase={context.case_key}\n",
            encoding="utf-8",
        )
        return {"marker_path": str(path), "exists": path.is_file()}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        path = Path(str((result or {}).get("marker_path") or ""))
        exists = path.is_file() and path.stat().st_size > 0
        return CaseResult(
            ok=exists,
            assertions=[
                {
                    "name": "evidence_file_written",
                    "expected": True,
                    "actual": exists,
                    "passed": exists,
                }
            ],
            message="证据文件已写入" if exists else "未找到证据文件",
            evidence=[
                {
                    "evidence_type": "LOG",
                    "storage_path": str(path) if exists else None,
                    "metadata": {"kind": "smoke_marker"},
                }
            ]
            if exists
            else [],
        )

    def cleanup(self, context: CaseContext) -> None:
        return None


class _SmokeSchemaCase:
    key = "TC-SMOKE-003"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        from issue_fix_bot.platform.bindings import open_platform_store

        store = open_platform_store(Path(context.repo_root))
        if store is None:
            return {"tables": [], "error": "platform_store_unavailable"}
        with store.db.connect() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name LIKE 'test_%' ORDER BY name"
            ).fetchall()
        names = [str(r[0]) for r in rows]
        return {"tables": names}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        tables = set((result or {}).get("tables") or [])
        required = {
            "test_suites",
            "test_cases",
            "test_runs",
            "test_case_runs",
            "test_evidence",
            "test_run_logs",
            "test_environments",
        }
        missing = sorted(required - tables)
        ok = not missing
        return CaseResult(
            ok=ok,
            assertions=[
                {
                    "name": "validation_tables_present",
                    "expected": sorted(required),
                    "actual": sorted(tables & required),
                    "passed": ok,
                    "missing": missing,
                }
            ],
            message="验证数据表已就绪" if ok else f"缺少数据表：{', '.join(missing)}",
        )

    def cleanup(self, context: CaseContext) -> None:
        return None


register_case(_SmokePassCase())
register_case(_SmokeEvidenceCase())
register_case(_SmokeSchemaCase())

SMOKE_SUITE = {
    "key": "smoke",
    "name": "冒烟测试",
    "description": "验证中心基础自检：能否跑通、能否判定结果、能否保存证据。",
    "category": "infrastructure",
    "cases": [
        {
            "key": "TC-SMOKE-001",
            "name": "基础断言通过",
            "description": "确认测试执行器能正常运行，并正确判定通过。",
            "test_type": "unit",
            "priority": "P0",
            "executor_key": "TC-SMOKE-001",
            "required": True,
            "sort_order": 0,
        },
        {
            "key": "TC-SMOKE-002",
            "name": "证据文件写入",
            "description": "确认测试过程能写出证据文件，方便事后核对。",
            "test_type": "integration",
            "priority": "P0",
            "executor_key": "TC-SMOKE-002",
            "required": True,
            "sort_order": 1,
        },
        {
            "key": "TC-SMOKE-003",
            "name": "验证数据表就绪",
            "description": "确认验证中心所需的数据表已经创建完成。",
            "test_type": "integration",
            "priority": "P0",
            "executor_key": "TC-SMOKE-003",
            "required": True,
            "sort_order": 2,
        },
    ],
}
