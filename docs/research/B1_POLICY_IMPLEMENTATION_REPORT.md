# B1 Policy 全入口门禁 — 实现报告

> 日期：2026-12-05  
> 范围：仅 B1（不含 B2–B5）  
> 状态：**核心平台入口已合入；独立 CLI/GHA 兼容边界已文档化**

---

## 1. 实施前代码定位清单

| 区域 | 位置 | 结论 |
| --- | --- | --- |
| 风险评估 | `platform/policy.py` · `evaluate_plan_risk` | 复用；产出 ALLOW / REQUIRE_APPROVAL / DENY |
| 执行入队 | `platform/runtime_adapter.py` · `execute_agent_instance` | **原无 Policy 校验**；入队前已接入 Gate |
| Orch 启动 | `start_ready_assignments` → `execute_agent_instance` | 间接受 Gate 约束；拒绝时写 `assignment_enqueue_denied` |
| HTTP Execute | `http_api.py` · `POST .../instances/{id}/execute` | 经 runtime；403 + `enqueued:false` |
| CLI | `cli.py` · `_agent` → `run_agent` | 有 Plan 绑定则 Gate；否则 independent |
| GHA | `.github/workflows/issue-fix.yml` | 未设 `platform_plan_id` → independent（已注释） |
| 关联模型 | `agent_instances.plan_id`；`orchestration_runs.plan_id`；`decisions.plan_id` + `plan_version_no` | 用于解析与版本绑定 |
| 审计 | `platform/audit.py` · `record_audit` | Gate 写 `execution_policy.evaluate` |

---

## 2. 修改文件列表

| 文件 | 原因 |
| --- | --- |
| `issue_fix_bot/platform/execution_policy.py` | **新增**统一 `assert_execution_allowed` / `ExecutionPolicyDenied` / 审计 |
| `issue_fix_bot/platform/runtime_adapter.py` | 入队前调用 Gate；Orch 拒绝记事件 |
| `issue_fix_bot/platform/http_api.py` | Policy 错误码 → 403/409；响应含 `enqueued` |
| `issue_fix_bot/cli.py` | `_enforce_cli_execution_policy` |
| `issue_fix_bot/models.py` | `RunContext` 可选 `platform_plan_id` / `platform_tenant_id` / `platform_agent_instance_id` |
| `.github/workflows/issue-fix.yml` | 兼容边界注释（不谎称已过平台审批） |
| `tests/test_platform_policy_execution_gate.py` | **新增** B1 场景测试 |

未改：B2 Integration/Delivery、B3 Sandbox、B4 Assignment 终态机、B5 Workflow、Policy 规则 DSL 本体。

---

## 3. 新增接口与调用链

```text
assert_execution_allowed(store, tenant_id, instance_id?, plan_id?, orch?, assignment?, source, ...)
  → ExecutionPolicyVerdict{ALLOW|APPROVAL_REQUIRED|DENY}
  → 拒绝：raise ExecutionPolicyDenied + audit(enqueued=false)
  → 允许：audit(enqueued=true) 后由调用方入队

HTTP Execute ──┐
Orch start ────┼──> execute_agent_instance ──> Gate ──> Queue.enqueue
CLI (bound) ───┘

CLI (unbound) ──> stderr 提示 independent ──> run_agent（不经平台 Gate）
GHA prepare context 无 plan 字段 ──> 同上 independent
```

**APPROVAL_REQUIRED 绝不映射为 ALLOW。**

---

## 4. 执行入口覆盖

| 入口 | 覆盖 | 说明 |
| --- | --- | --- |
| HTTP `POST /api/agents/instances/{id}/execute` | **是** | 经 runtime Gate |
| Orchestration `start` → assignments | **是** | 每个入队前重新 Gate |
| CLI + `platform_plan_id` | **是** | 同 Gate |
| CLI 无 Plan 绑定 | 兼容 | independent；审计/stderr 标明未过平台审批 |
| GHA issue-fix | 兼容 | 同独立 CLI；工作流头注释 |
| Runtime 直接调用 | **是** | Gate 在 enqueue 之前，无法绕过 |

---

## 5. 数据模型变化

- **无新表 / 无迁移。**  
- `RunContext` 新增可选平台绑定字段（默认 `None`，旧 context JSON 兼容）。  
- 审批绑定：`decisions.plan_version_no` vs `development_plans.version_no`；风险升级用 live `evaluate_plan_risk` vs 审批时 `decision.risk_level`。

---

## 6. 兼容性说明

1. **无 `plan_id` 的 Agent Instance HTTP 执行**仍允许（independent），并写审计 `independent_mode=true`。这保留既有 `test_execute_instance_enqueues_task` 行为，但**不声称**已通过平台审批。已知残留：故意不挂 Plan 的高风险实例仍可独立入队 — 见限制。  
2. **经典 GHA / CLI** 不强制建 Plan。  
3. **绑定 Plan 但平台库不可用** → CLI **拒绝执行**（防伪旁路）。

---

## 7. 已知限制

1. **Gate 与 enqueue 非同一 SQLite 事务**：采用 double-read 缓解；撤销竞态无法在当前架构 100% 消除（报告诚实记录）。  
2. **独立 Instance 无 Plan** 仍是平台旁路面；完整闭合需产品强制「执行必须挂 Plan」（建议 B1.1，本批未做以免破坏独立 CLI 承诺）。  
3. **工具/能力参数**：Gate 记录 template tools/capabilities 到审计；未与 Decision 快照做强等比较（Decision 表无该快照列）。版本号 + 风险重算覆盖主要篡改面。  
4. **授权通过后的重复合法入队**仍可能（非 B4 幂等范围）；未授权重复请求不会入队（已测）。

---

## 8. 未完成 / 不宣称完成的事项

- 未强制「所有 CLI/GHA 必须 Platform Plan」。  
- 未解决全部 TOCTOU（需队列侧条件入队或 DB 锁，超出本批最小改动）。  
- 未改 B2–B5。

---

## 9. 完成标准自检

| 标准 | 结果 |
| --- | --- |
| HTTP Execute 无法绕过（关联 Plan） | **满足**（测试） |
| Orchestration 无法绕过 | **满足**（测试） |
| 关联 Plan 的 CLI 无法绕过 | **满足**（测试） |
| 审批状态与版本/风险校验 | **满足**（测试） |
| 未授权不入 Queue | **满足**（测试） |
| 拒绝可审计 | **满足**（测试） |
| 独立 CLI 未无理由破坏 | **满足** |
| 相关测试真实通过 | **满足**（见 TEST_REPORT） |

**B1 平台门禁目标：已完成。** 独立模式边界为有意兼容，已在报告与 GHA 注释中标明，不谎称「全宇宙入口均强制 Plan」。
