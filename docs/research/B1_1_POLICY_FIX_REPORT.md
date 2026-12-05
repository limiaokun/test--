# B1.1 Policy 旁路修复 — 实现报告

> 角色：Agent A（实现）  
> 日期：2026-12-05  
> 基线独立 QA：`B1_POLICY_INDEPENDENT_TEST_REPORT.md` → **FAIL**（CRF-01/02/03 等）  
> Git HEAD（未单独提交 B1.1）：`36b1a03c196851a18e3605b60637d1c30fb71178`  
> 工作区：含本报告所述改动（相对 HEAD 未提交）  
> **本报告不宣称 B1 整体 PASS**；仅记录 B1.1 旁路修复范围与限制。

---

## 1. 目标（对照独立 QA）

| ID | 问题 | B1.1 处置 |
| --- | --- | --- |
| CRF-01 | `POST /api/tasks/{id}/retry` 重入队无 Gate | **已修**：平台 Agent payload 入队前 `authorize_platform_job_payload` |
| CRF-02 | `recover_task(requeue)` 无 Gate | **已修**：同上；拒绝时 `ok=false` + `enqueued=false` |
| CRF-03 | 无 Plan Instance → independent ALLOW（HTTP） | **已收紧**：`source∈{http,runtime,orchestration,other}` → `DENY plan_required`；**CLI 无绑定仍 independent** |
| CRF-04 | Gate→enqueue 非事务 TOCTOU | **缓解**：worker `claim_next` 后对平台 Agent job **claim-time 再鉴权**；入队侧仍非原子 |
| CRF-05 | tools/capabilities 未与 Decision 强绑定 | **未改**（表结构无该列；仍仅审计） |
| — | 全局 enqueue 旁路扫描 | 见 §3 |

---

## 2. 修改文件清单

| 文件 | 变更要点 |
| --- | --- |
| `issue_fix_bot/platform/execution_policy.py` | 无 Plan 平台源 DENY；`is_platform_agent_payload` / `authorize_platform_job_payload` / `policy_error_http_status` / `resolve_tenant_id_for_platform_payload` |
| `issue_fix_bot/platform/runtime_adapter.py` | `build_client_payload` 写入 `tenant_id`（供 worker 复核） |
| `issue_fix_bot/platform/http_api.py` | retry 前 Gate；recover 拒绝映射 403/409；execute 错误码复用 `policy_error_http_status`（含 `plan_required`） |
| `issue_fix_bot/platform/recovery.py` | requeue 前 Gate；拒绝不入队 |
| `issue_fix_bot/queue.py` | `process_one_job` claim 后平台 Agent 再鉴权，失败 `mark_failure` |
| `tests/test_platform_policy_execution_gate.py` | standalone→DENY；+retry/recover/worker B1.1 用例 |
| `tests/test_b1_policy_independent_qa.py` | 无 Plan 期望改为 403 `plan_required` |
| `tests/test_platform_runtime_adapter.py` | execute 用例绑定低风险 Plan |

---

## 3. 全局 enqueue 路径审计

| 路径 | Gate？ | 说明 |
| --- | --- | --- |
| `runtime_adapter.execute_agent_instance` → `queue.enqueue` | **是**（既有 B1） | Plan 门禁 + 现要求平台源有 Plan |
| HTTP `POST .../instances/{id}/execute` | **是** | 经 runtime |
| Orch start → assignments | **是** | 经 runtime |
| HTTP `POST /api/tasks/{id}/retry` | **是（B1.1）** | 仅 `is_platform_agent_payload` |
| `recovery.recover_task(requeue)` | **是（B1.1）** | 同上 |
| Worker `process_one_job` | **claim 再鉴权（B1.1）** | 已入队 job 执行前 |
| `enqueue_webhook_decision` / controlplane / CLI 经典 webhook | **否（有意）** | 非平台 Agent payload；不伪称平台审批 |
| Validation `create_and_enqueue_run` | **否** | `source=validation_runner`；`is_platform_agent_payload` 排除 |
| CLI `_agent` + Plan 绑定 | **是（既有）** | 无绑定 = independent |

---

## 4. 平台 Instance vs 独立 CLI 边界（澄清）

| 场景 | 行为 |
| --- | --- |
| 平台 HTTP / runtime / orchestration / worker-requeue **无 Plan** | **DENY** `plan_required`；`enqueued=false` |
| CLI **无** `platform_plan_id` / tenant 绑定 | **ALLOW independent**；stderr/审计标明非平台审批 |
| CLI **有** Plan 绑定 | 走完整 Gate（与 HTTP 同决策语义） |
| GHA `issue-fix.yml` 无平台字段 | 独立 CLI 语义（工作流注释）；非平台 Policy PASS |

---

## 5. Decision 撤销 / 并发控制

| 机制 | 作用 |
| --- | --- |
| Gate 内 Decision/Plan 二次读 | 缩小评估窗口（B1） |
| retry / recover 再 Gate | 撤销后不能二次入队（B1.1） |
| worker claim-time Gate | 已入队 job 在执行前可因撤销失败（缓解 CRF-04） |
| Decision 表乐观锁 / 撤销级联删队列 | **未实现**；极端并发仍可能短暂存在「已 ALLOW 尚未 claim」的 pending job |

---

## 6. 已知限制（不得粉饰）

1. **Enqueue 与 Gate 仍非同一 DB 事务**；claim 再鉴权是执行侧补偿，不是入队原子性证明。  
2. **历史队列 job 可能缺少 `tenant_id`**：worker 回退 `resolve_tenant_id_for_repository`；仍失败则 `policy_denied: tenant_unresolved`。  
3. **经典 webhook / validation 入队不经 Agent Policy**（边界清晰，勿与平台 Agent 混谈）。  
4. **B1 未整体签字 PASS**；需 Agent B 在本工作区/提交后独立复测。  
5. **未做** 真 GHA、多进程 Decision 撤销压力套件。

---

## 7. 与独立 QA FAIL 项对照结论

- CRF-01 / CRF-02：**实现侧已关闭旁路**（测试见 `B1_1_POLICY_TEST_REPORT.md`）。  
- CRF-03：**平台路径已收紧**；CLI independent 保留。  
- CRF-04：**缓解未根除**。  
- 整体 B1：**不得据此标 PASS**。
