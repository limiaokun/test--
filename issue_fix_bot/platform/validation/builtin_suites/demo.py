"""P0 demo suite: intentional fail / cancel / timeout cases (isolated from smoke)."""

from __future__ import annotations

import time
from typing import Any

from issue_fix_bot.platform.validation.models import (
    CaseContext,
    CaseResult,
    ValidationCancelled,
)
from issue_fix_bot.platform.validation.registry import register_case


class _FailDemoCase:
    key = "TC-P0-FAIL-DEMO"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        return {"left": 1, "right": 2}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        left = int((result or {}).get("left", 0))
        right = int((result or {}).get("right", 0))
        ok = left == right
        return CaseResult(
            ok=ok,
            assertions=[
                {
                    "name": "intentional_fail",
                    "expected": f"{left} == {left}",
                    "actual": f"{left} == {right}",
                    "passed": ok,
                }
            ],
            message="演示失败用例：1 == 2" if not ok else "不应通过",
            error=None if ok else "1 == 2",
        )

    def cleanup(self, context: CaseContext) -> None:
        return None


class _CancelDemoCase:
    """Sleeps in short chunks so cancel_requested can stop it mid-flight."""

    key = "TC-P0-CANCEL-DEMO"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        total = float((context.config or {}).get("sleep_sec", 6))
        step = 0.2
        elapsed = 0.0
        while elapsed < total:
            context.check_cancelled()
            time.sleep(step)
            elapsed += step
        return {"slept": elapsed}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        return CaseResult(
            ok=True,
            assertions=[{"name": "cancel_demo_completed", "passed": True}],
            message="取消演示用例跑完了（未被取消）",
        )

    def cleanup(self, context: CaseContext) -> None:
        return None


class _TimeoutDemoCase:
    key = "TC-P0-TIMEOUT-DEMO"

    def prepare(self, context: CaseContext) -> None:
        return None

    def execute(self, context: CaseContext) -> dict[str, Any]:
        # Longer than config.timeout_sec so runner forces TIMEOUT.
        total = float((context.config or {}).get("sleep_sec", 5))
        step = 0.2
        elapsed = 0.0
        while elapsed < total:
            context.check_cancelled()
            time.sleep(step)
            elapsed += step
        return {"slept": elapsed}

    def verify(self, context: CaseContext, result: Any) -> CaseResult:
        return CaseResult(
            ok=True,
            assertions=[{"name": "timeout_demo_completed", "passed": True}],
            message="超时演示用例跑完了（未被超时打断）",
        )

    def cleanup(self, context: CaseContext) -> None:
        return None


register_case(_FailDemoCase())
register_case(_CancelDemoCase())
register_case(_TimeoutDemoCase())

DEMO_SUITE = {
    "key": "p0_demo",
    "name": "P0 演示套件",
    "description": "与业务冒烟隔离：故意失败、可取消、可超时，仅用于验收异常路径。",
    "category": "infrastructure",
    "cases": [
        {
            "key": "TC-P0-FAIL-DEMO",
            "name": "故意失败演示",
            "description": "断言 1==2，必须记成未通过，不能伪装通过。",
            "test_type": "unit",
            "priority": "P0",
            "executor_key": "TC-P0-FAIL-DEMO",
            "required": False,
            "sort_order": 0,
        },
        {
            "key": "TC-P0-CANCEL-DEMO",
            "name": "执行中取消演示",
            "description": "会睡眠数秒；取消后应停止并记成已取消，不能仍记已通过。",
            "test_type": "integration",
            "priority": "P0",
            "executor_key": "TC-P0-CANCEL-DEMO",
            "config": {"sleep_sec": 6, "timeout_sec": 30},
            "required": False,
            "sort_order": 1,
        },
        {
            "key": "TC-P0-TIMEOUT-DEMO",
            "name": "超时演示",
            "description": "睡眠长于超时阈值，应记成已超时。",
            "test_type": "integration",
            "priority": "P0",
            "executor_key": "TC-P0-TIMEOUT-DEMO",
            "config": {"sleep_sec": 5, "timeout_sec": 1},
            "required": False,
            "sort_order": 2,
        },
    ],
}

# Silence unused import lint for ValidationCancelled in this module when only raised via check.
_ = ValidationCancelled
