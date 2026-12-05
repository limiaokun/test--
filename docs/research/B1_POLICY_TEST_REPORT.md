# B1 Policy 全入口门禁 — 测试报告

> 日期：2026-12-05  
> 执行环境：Windows / Python 3.13.14 / pytest 8.4.2

---

## 1. 实际执行命令

```bash
uv run pytest tests/test_platform_policy_execution_gate.py tests/test_platform_runtime_adapter.py tests/test_platform_orchestrations.py -v --tb=line
```

**结果：19 passed in ~20.7s（exit 0）**

分项：

| 文件 | 数量 | 结果 |
| --- | --- | --- |
| `tests/test_platform_policy_execution_gate.py` | 12 | 全部 PASSED |
| `tests/test_platform_runtime_adapter.py` | 4 | 全部 PASSED（含原 standalone enqueue） |
| `tests/test_platform_orchestrations.py` | 3 | 全部 PASSED |

未删除、未放宽既有负向/编排断言。

---

## 2. 核心场景结果

| # | 场景 | 测试 | 结果 | 证据要点 |
| --- | --- | --- | --- | --- |
| 1 | 低风险 ALLOW 入队 | `test_low_risk_allow_enqueues` | **PASSED** | HTTP 200；queue +1；audit `ALLOW`/`enqueued` |
| 2 | 高风险未审批拒绝 | `test_high_risk_unapproved_http_rejected_no_job` | **PASSED** | HTTP 403 `approval_required`；queue 不变；无 execution 行 |
| 3 | 高风险已审批允许 | `test_high_risk_approved_allows_enqueue` | **PASSED** | resolve APPROVED 后 200 QUEUED |
| 4 | DENY 拒绝 | `test_deny_critical_rejected` | **PASSED** | 403/409；`policy_denied` 或 `plan_not_executable` |
| 5 | Decision 属其它 Plan | `test_decision_for_other_plan_rejected` | **PASSED** | plan_b 仍 APPROVAL_REQUIRED |
| 6 | 审批撤销后拒绝 | `test_revoked_approval_rejected` | **PASSED** | CANCELLED decision+plan → Denied |
| 7 | 参数/版本不一致 | `test_stale_plan_version_requires_reapproval` | **PASSED** | `decision_stale_plan_version` |
| 8 | HTTP 不能绕过 | 同 #2 | **PASSED** | |
| 9 | Orch Start 不能绕过 | `test_orchestration_start_respects_gate` | **PASSED** | `executions=[]`；`assignment_enqueue_denied` 事件；queue 不变 |
| 10 | CLI 关联 Plan | `test_cli_bound_plan_cannot_bypass` | **PASSED** | `RuntimeError` 含 `approval_required` |
| 11 | 独立 CLI 兼容 | `test_cli_independent_mode_allowed` | **PASSED** | 无异常 |
| 12 | 拒绝无 Queue Job | #2/#4/#12 | **PASSED** | `_queue_job_count` 断言 |
| 13 | 拒绝有审计 | #1/#2 | **PASSED** | `execution_policy.evaluate` |
| 14 | 未授权重复不入队 | `test_duplicate_unauthorized_does_not_enqueue` | **PASSED** | 3×403；queue 不变 |
| — | Standalone 无 Plan HTTP | `test_standalone_http_without_plan_still_enqueues` | **PASSED** | 兼容 + `independent_mode` 审计 |

---

## 3. 数据库 / Queue 证据方式

- Queue：`JobQueue.list_jobs()` 计数前后对比（fleet `queue_directory` 指向临时目录）。  
- Executions：`store.list_agent_executions` 在拒绝路径为空。  
- Audit：`store.list_audit_logs(action 过滤 execution_policy.evaluate)`。  
- Orch：`list_orchestration_events` 含 `assignment_enqueue_denied`。

---

## 4. 未执行项目

| 项 | 原因 |
| --- | --- |
| 真 GitHub Actions runner 联调 | 本机未触发 workflow；以 CLI 绑定/独立单测 + 工作流注释为准 |
| 多进程并发撤销 Decision 竞态加压 | 架构限制已在实现报告说明；未做压力套件 |
| 浏览器黑盒 | 非 B1 范围 |

---

## 5. 已知风险

1. Gate→enqueue 非原子：极端并发下审批刚撤销仍可能入队（二次读降低窗口，未根除）。  
2. 无 Plan 的独立 Instance 仍可 HTTP 入队（有意兼容；审计标记 independent）。  
3. CLI 绑定要求显式 `platform_tenant_id`，误配会硬失败（安全偏向）。

---

## 6. 统计摘要

| 指标 | 值 |
| --- | --- |
| 本报告命令收集用例 | 19 |
| 通过 | **19** |
| 失败 | **0** |
| 跳过 | 0 |
