# B1.1 Policy 旁路修复 — 测试报告

> 角色：Agent A（实现自测）  
> 日期：2026-12-05  
> Git HEAD：`36b1a03c196851a18e3605b60637d1c30fb71178`（工作区含 B1.1 未提交改动）  
> **本报告 ≠ 独立 QA PASS**；供 Agent B 复测对照。

---

## 1. 执行命令与结果

```bash
uv run pytest tests/test_platform_policy_execution_gate.py \
  tests/test_b1_policy_independent_qa.py -v --tb=short
# → 21 passed in ~32s (exit 0)

uv run pytest tests/test_platform_runtime_adapter.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b1_policy_independent_qa.py \
  tests/test_platform_recovery.py -q --tb=line
# → 29 passed (exit 0)
```

| 文件 | 数量 | 结果 |
| --- | --- | --- |
| `tests/test_platform_policy_execution_gate.py` | 15 | PASSED（含 3 个 B1.1 新增） |
| `tests/test_b1_policy_independent_qa.py` | 6 | PASSED（含原 retry-after-revoke 负向） |
| `tests/test_platform_runtime_adapter.py` | 4 | PASSED |
| `tests/test_platform_recovery.py` | 4 | PASSED（经典 webhook 无 Plan payload 仍可 requeue） |

未削弱独立 QA 负向断言；原 `test_qa_retry_after_decision_revoked` 现按 403/409 + queue 不变通过。

---

## 2. B1.1 核心场景

| ID | 场景 | 测试 | 结果 | 证据 |
| --- | --- | --- | --- | --- |
| B1.1-01 | 撤销后 HTTP retry 拒绝 | `test_b11_retry_after_revoke_denied` / `test_qa_retry_after_decision_revoked` | **PASSED** | status∈{403,409}；`enqueued:false`；queue 不变 |
| B1.1-02 | 撤销后 recover requeue 拒绝 | `test_b11_recover_requeue_after_revoke_denied` | **PASSED** | `ok=false`；error∈plan_not_executable/…；queue 不变 |
| B1.1-03 | 撤销后 worker claim 失败 | `test_b11_worker_claim_reauth_after_revoke` | **PASSED** | job `failed/dead`；error 含 `plan_not_executable` |
| B1.1-04 | 平台无 Plan DENY | `test_standalone_http_without_plan_denied` / `test_qa_platform_instance_without_plan_denied` | **PASSED** | 403 `plan_required`；queue 不变 |
| B1.1-05 | 独立 CLI 仍可用 | `test_cli_independent_mode_allowed` | **PASSED** | 无异常 |
| B1.1-06 | 低风险绑定 Plan 仍入队 | `test_low_risk_allow_enqueues` / runtime enqueue | **PASSED** | 200 QUEUED |
| B1.1-07 | 既有 recovery 经典 job | `test_platform_recovery.py` | **PASSED** | 无 `agent_instance_id` 的 job 不受 Agent Policy 误杀 |

---

## 3. 独立 QA 矩阵复跑（同文件）

| 原 ID | 结果 | 备注 |
| --- | --- | --- |
| TEST-005 未批 HTTP | PASSED | |
| TEST-006 Orch | （编排套件另跑 PASSED） | |
| 撤销后 execute | PASSED | |
| 撤销后 **retry** | **PASSED**（原 FAIL 项） | CRF-01 关闭证据 |
| 并发未授权 execute | PASSED | 12×403 |
| Gate→enqueue TOCTOU 探测 | PASSED | `execute_agent_instance` 二次 Gate |
| 无 Plan 平台 Instance | **PASSED（期望已改为 DENY）** | 不再文档化为 ALLOW 旁路 |

---

## 4. 证据方式

- Queue：`JobQueue.list_jobs()` / `_queue_job_count` 前后对比。  
- HTTP：`handle_platform_request` status + `enqueued` / `error` JSON。  
- Audit：`execution_policy.evaluate`（含 deny）。  
- Worker：`process_one_job` 后 `job.status` + `last_error`。  
- DB：每测例 `tmp_path` + `ISSUE_FIX_BOT_PLATFORM_DB`；未污染本机业务库。

---

## 5. 未覆盖 / 已知缺口

| 项 | 说明 |
| --- | --- |
| 多进程 Gate 与 enqueue 竞态加压 | 仅单进程表征；claim 再鉴权为补偿 |
| 真 GHA runner | 未触发 |
| Agent B 独立复测签字 | **未做**；不得据此写 B1 PASS |
| Decision 乐观锁 / 撤销级联清队列 | 未实现 |

---

## 6. 统计

| 指标 | 值 |
| --- | --- |
| 本批合并命令通过数 | **29 passed** |
| 独立 QA 文件 | **6 passed**（含原 FAIL 的 retry 探针） |
| 断言放宽 | **无** |
| B1 整体结论 | **未签字**（仅 B1.1 自测绿） |
