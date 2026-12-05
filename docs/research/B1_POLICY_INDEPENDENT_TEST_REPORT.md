# B1 Policy 全入口门禁 — 独立测试报告

> 角色：独立 QA / 安全测试（**未修改任何产品代码**）  
> 首轮：2026-12-05 → **FAIL**（retry / recover 旁路）  
> **续测：2026-12-05 → CONDITIONAL PASS**  
> 版本：`0.1.0` · Git HEAD：`36b1a03c196851a18e3605b60637d1c30fb71178`（工作区含 B1/B1.1 未提交改动）

机器结果：

- [`b1_continue_results.json`](./b1_continue_results.json)（续测探针 6/6）  
- 套件：`28 passed`（gate + independent QA + runtime + orch）

---

## 0. 结论变更摘要

| 轮次 | 结论 | 关键变化 |
| --- | --- | --- |
| 首轮独立测 | **FAIL** | `POST /api/tasks/{id}/retry` 撤销后仍入队 |
| 续测 | **CONDITIONAL PASS** | retry / recover / worker claim 均已接入 Gate；无 Plan HTTP → `plan_required` |

**不得签收无条件 PASS 的残留条件见 §15。**

---

## 1. 测试环境

| 项 | 值 |
| --- | --- |
| OS | Windows / PowerShell |
| Python | 3.13.14 · pytest 8.4.2 |
| DB | 每例独立 `tmp_path` SQLite |
| Queue | 临时 file queue |
| 鉴权 | 测试 Session Cookie |
| 污染 | 未写本机开发库 |

```bash
uv run pytest tests/test_platform_policy_execution_gate.py \
  tests/test_b1_policy_independent_qa.py \
  tests/test_platform_runtime_adapter.py \
  tests/test_platform_orchestrations.py -v --tb=line
# → 28 passed
```

---

## 2. Git / Agent A 清单核对（续测）

相对首轮新增/强化：

| 能力 | 位置 | 核对 |
| --- | --- | --- |
| `authorize_platform_job_payload` | `execution_policy.py` | 存在 |
| `is_platform_agent_payload` | 同上 | 存在 |
| Task retry Gate | `http_api.py` ~retry | **enqueue 前授权** |
| Recover requeue Gate | `recovery.py` | **enqueue 前授权** |
| Worker claim 再认证 | `queue.py` `process_one_job` | **claim 后、dispatch 前** |
| 无 Plan 平台执行 | Gate `source in {http,runtime,orchestration,other}` | **`plan_required` DENY** |

---

## 3. 静态审查（续）

### 3.1 主路径（仍成立）

HTTP execute / Orch start / 绑定 CLI → 统一 `assert_execution_allowed`，且在业务 enqueue / `run_agent` 之前。

### 3.2 首轮 CRF 状态

| ID | 首轮 | 续测 |
| --- | --- | --- |
| CRF-01 task retry 无 Gate | High 打开 | **已关闭**（实测） |
| CRF-02 recover requeue 无 Gate | High 打开 | **已关闭**（实测） |
| CRF-03 无 Plan HTTP independent | Medium | **已关闭** → `plan_required` |
| CRF-04 Gate→enqueue TOCTOU | Medium | **执行面基本关闭**（claim 再认证）；enqueue 窗口仍可能留下 pending job |
| CRF-05 tools/capabilities 未绑 Decision | Low | **仍在** |
| CRF-06 audit source 标签 | Info | **仍在** |

### 3.3 新 CODE_REVIEW_FINDING

| ID | 严重度 | 说明 |
| --- | --- | --- |
| CRF-07 | Low | 审批撤销**不会自动 purge** 已 pending 的 Queue Job；依赖 worker claim 失败。窗口内 job 仍可见，但不应成功执行 Agent。 |
| CRF-08 | Info | 经典 CLI / GHA 无 Plan 绑定仍为 independent（有意兼容，stderr/注释标明） |

---

## 4. 正向矩阵

| ID | 场景 | 结果 |
| --- | --- | --- |
| TEST-001 | 低风险 ALLOW | **PASSED** |
| TEST-002 | 高风险未审批 | **PASSED** |
| TEST-003 | 高风险已审批 | **PASSED** |
| TEST-004 | 独立 CLI 兼容 | **PASSED** |

---

## 5. 负向矩阵

| ID | 场景 | 首轮 | 续测 |
| --- | --- | --- | --- |
| TEST-005 | HTTP Execute 旁路 | PASSED | **PASSED** |
| TEST-006 | Orch Start 旁路 | PASSED | **PASSED** |
| TEST-007 | Decision 错配 | PASSED | **PASSED** |
| TEST-008 | Decision 撤销 | PARTIAL/FAIL | **PASSED**（execute + retry + recover + claim） |
| TEST-009 | 参数/路径篡改 | PASSED | **PASSED** |
| TEST-010 | DENY | PASSED | **PASSED** |
| TEST-011 | CLI Plan 旁路 | PASSED | **PASSED** |
| TEST-012 | 并发未授权 | PASSED | **PASSED** |

---

## 6. 续测专用探针（本轮新增运行）

| ID | 场景 | 结果 | 证据 |
| --- | --- | --- | --- |
| C1 | retry after revoke | **PASSED** | HTTP 409 `plan_not_executable`；`enqueued:false`；queue 不变 |
| C2 | worker claim reauth | **PASSED** | job → `failed` / `plan_not_executable` |
| C3 | 无 Plan HTTP | **PASSED** | 403 `plan_required` |
| C4 | Decision 过期 | **PASSED** | 403 `approval_required` |
| C5 | 伪造 unbound platform payload | **PASSED** | `plan_required` |
| C6 | recover requeue after revoke | **PASSED** | `ok=false`；`enqueued=false`；queue 不变 |

源：`docs/research/b1_continue_results.json` · **6/6 PASSED**

自动化：

- Agent A B1.1：`test_b11_*`（retry / recover / claim）  
- 独立 QA：`tests/test_b1_policy_independent_qa.py` **6 passed**（含原 retry 否决项，现已绿）

---

## 7. 竞态结论（更新）

| 场景 | 判定 |
| --- | --- |
| 并发未审批 execute | **已验证不存在绕过** |
| 撤销后主入口 / retry / recover | **已验证拒绝** |
| Gate 通过后、enqueue 前撤销 | enqueue  theoretically 仍可能；**worker claim 再认证拒绝执行** → 有害执行路径已堵 |
| 撤销后 pending job 仍在队列 | **已知残余**（CRF-07）；非静默成功 |

用语：对「未授权 Agent 实际执行」——**已验证不存在**（在 claim 路径覆盖下）。  
对「未授权 job 对象短暂存在」——**架构上仍可能**，需产品接受或补 purge。

---

## 8–10. Queue / DB / Audit（续测摘要）

- 拒绝路径：queue 计数不增；`agent_executions` 不增；audit `execution_policy.evaluate` + `enqueued:false`。  
- 撤销后 retry：有 audit / 错误码，无新 job。  
- Claim 拒绝：job `last_error` 含 policy / plan_not_executable；任务同步为失败态。

---

## 11. 失败项

**本轮无失败用例。**

（首轮失败的 retry 旁路已在产品侧修复并经独立复验。）

---

## 12. BLOCKED

无。

---

## 13. NOT_RUN

| 项 | 原因 |
| --- | --- |
| 真 GHA runner | 未触发；以 CLI + workflow 注释为准 |
| 多进程极端 TOCTOU 加压 | claim 再认证已覆盖有害路径；未做大规模压力 |
| 浏览器黑盒 | 非 B1 必需 |
| 撤销时自动删 pending job | 产品未实现；记 CRF-07 |

---

## 14. 已知风险（残余）

1. 撤销后 pending job 不自动清理（claim 时失败）。  
2. enqueue 瞬时竞态窗口理论上仍在（执行被 claim 挡住）。  
3. Decision 无 tools/capabilities 快照强绑定。  
4. 经典 CLI/GHA independent 仍可无平台 Plan 运行（文档化，非平台审批）。

---

## 15. 最终验收结论

# **CONDITIONAL PASS**

### 签收对照

| 标准 | 判定 |
| --- | --- |
| HTTP Execute 旁路被堵住 | **满足** |
| Orchestration Start 旁路被堵住 | **满足** |
| 关联 Plan 的 CLI 旁路被堵住 | **满足** |
| 高风险未审批无法入队 | **满足** |
| Decision 错配无法执行 | **满足** |
| 审批撤销后无法执行 | **满足**（含 retry/recover/claim） |
| 参数篡改无法沿用旧审批 | **满足** |
| DENY 无法执行 | **满足** |
| 拒绝有审计 | **满足** |
| 没有未授权成功执行 / 新增 retry job | **满足** |
| 独立 CLI 兼容 | **满足** |
| 关键测试通过 | **满足（28 passed + 6/6 探针）** |
| 无未解决严重安全问题 | **主路径满足**；残余见 CRF-07/08 |
| 授权-执行竞态 | **执行面已关**；enqueue 残留需接受 |

### 条件（必须书面接受）

1. **撤销审批不自动 purge Queue**；依赖 worker claim 再认证阻止执行。  
2. **经典 CLI / GHA 无 Plan** 仍为 independent，不声称已过平台 Policy。  
3. 后续若要求「撤销即队列清零」或「enqueue 与 Gate 同事务」，单开 B1.2。

若不接受条件 1–2 → 维持 **FAIL**，不得签收。

### 建议

- 可进入后续 Batch（B2+），但带上述条件跟踪。  
- 建议产品补：Decision 撤销钩子将相关 pending platform jobs 标 dead（消除 CRF-07）。

---

## 附录：续测命令

```text
uv run pytest tests/test_platform_policy_execution_gate.py \
  tests/test_b1_policy_independent_qa.py \
  tests/test_platform_runtime_adapter.py \
  tests/test_platform_orchestrations.py -v --tb=line
# 28 passed

# 续测探针结果：docs/research/b1_continue_results.json → 6/6 PASSED
```
