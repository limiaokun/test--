# B4 固定提交冒烟复验报告

> 角色：Agent B（独立 QA）  
> 日期：2026-12-05  
> 目标 Commit：`9c20626df272ba0bfc50892b50e29f67dbbf9d61`  
> 产品代码修改：**无**  
> B4 验收结论：**未改写**（仍为 CONDITIONAL PASS，见 `B4_FINAL_ACCEPTANCE.md`）  
> Known Limitations：**未重新评估**

---

## 最终判断

**REGRESSION**（相对原始 `B4_QA_REPORT.md` 的 combined 82/82）

| 层 | 结果 |
| --- | --- |
| B4 独立 QA（20） | **CONFIRMED** — 20 passed |
| Combined + B1/B2/B2.1 | **REGRESSION** — 81 passed / **1 failed** |
| B4 CONDITIONAL PASS 结论 | **不变**（本报告不重新签收/改写） |

根因：**非** B4 Assignment 调度逻辑相对归档提交发生漂移；而是原始 Agent B 快照工作区含有 **未纳入 git 的** `issue_fix_bot/platform/validation/`（P0），而干净检出 `9c20626` **不含**该包。`process_one_job` 在 B1 时代已硬依赖 `issue_fix_bot.platform.validation.runner`，导致 clean pin 上 `test_b11_worker_claim_reauth_after_revoke` 以 `ModuleNotFoundError` 失败，而非策略拒绝文案。

---

## 1. 实际测试 Commit / 工作区

| 项 | 值 |
| --- | --- |
| 目标 Commit | `9c20626df272ba0bfc50892b50e29f67dbbf9d61` |
| 主工作区 HEAD（复验时） | `41552e969a0ba3e812d8ee40cef89b7301ec11c3`（仅回写归档 SHA 文档一行） |
| 主工作区状态 | **不干净**（P0 Validation 前端/后端、其它 research 未跟踪改动） |
| 实际执行树 | `git worktree` 分离检出 → `C:\Users\17788\AppData\Local\Temp\b4-smoke-9c20626` |
| 执行树 HEAD | `9c20626df272ba0bfc50892b50e29f67dbbf9d61` |
| 执行树 `git status --porcelain` | **空（干净）** |
| Python / pytest | 3.13.14 / 8.4.2（主仓 `.venv`） |

`9c20626..41552e9` 差异：仅 `docs/research/B4_FINAL_ACCEPTANCE.md` 一行 SHA 回写；**`issue_fix_bot/` / `tests/` 无差异**。

---

## 2. 目标 Commit 内容核验

`9c20626` 包含：

**实现：** `assignment_scheduler.py`、`execution_environment.py`，以及对 `db.py` / `store.py` / `http_api.py` / `runtime_adapter.py` / `execution_runner.py` / `queue.py` 的 B4 接线。

**独立 QA 测试：**

- `tests/test_b4_assignment_independent_qa.py`
- `tests/test_b4_assignment_concurrency.py`
- `tests/test_b4_assignment_policy_isolation.py`
- （另有 Agent A）`tests/test_b4_assignment_scheduler.py`

**归档文档：** `B4_ARCHITECTURE_REVIEW.md`、`B4_IMPLEMENTATION.md`、`B4_TEST_GUIDE.md`、`B4_KNOWN_LIMITATIONS.md`、`B4_QA_BASELINE.md`、`B4_QA_REPORT.md`、`B4_QA_RESULTS.json`、`B4_FINAL_ACCEPTANCE.md`

**不在 Commit 内（但对原始 combined 有影响）：** `issue_fix_bot/platform/validation/`（工作区未跟踪；`git ls-tree 9c20626` 无 validation 路径）。

---

## 3. 执行命令

```text
# 干净 worktree
git worktree add %TEMP%\b4-smoke-9c20626 9c20626df272ba0bfc50892b50e29f67dbbf9d61
cd %TEMP%\b4-smoke-9c20626

# 独立 QA
<path-to-main>\.venv\Scripts\python.exe -m pytest \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py -v --tb=line
# → 20 passed in 36.09s
# 日志：%TEMP%\b4-smoke-9c20626\b4_independent_smoke.log

# Combined（与 B4_QA_REPORT 相同文件列表）
<path-to-main>\.venv\Scripts\python.exe -m pytest \
  tests/test_b4_assignment_scheduler.py \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py \
  tests/test_b1_policy_independent_qa.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py -v --tb=line
# → 1 failed, 81 passed in 179.44s
# 日志：%TEMP%\b4-smoke-9c20626\b4_combined_smoke.log
```

---

## 4. 结果分类

### 4.1 PASSED（本轮实际执行）

**B4 独立 QA — 20 passed**（证据：`b4_independent_smoke.log` 末行 `20 passed in 36.09s`）

| 文件 | 收集数 | 状态 |
| --- | ---: | --- |
| `test_b4_assignment_independent_qa.py` | 11 | PASSED |
| `test_b4_assignment_concurrency.py` | 4 | PASSED |
| `test_b4_assignment_policy_isolation.py` | 5 | PASSED |

**Combined 中其余 81 项** — PASSED（含 B4 自测 10 + 独立 20 + B1/B2/B2.1；证据：`b4_combined_smoke.log` 摘要 `81 passed`）。

未把 NOT_RUN / Known Limitation 项标为 PASSED。未把可控 dispatch/claim/complete 描述为真实 Worker LLM 执行。

### 4.2 FAILED

| 测试 | 期望（相对原 QA） | 实际 | 证据 |
| --- | --- | --- | --- |
| `tests/test_platform_policy_execution_gate.py::test_b11_worker_claim_reauth_after_revoke` | job failed/dead 且 error 含 plan/policy/decision | job `failed`，但 `last_error=ModuleNotFoundError: No module named 'issue_fix_bot.platform.validation'` | combined log + 单测复现 |

影响：B1 worker claim 再鉴权用例在 **clean pin** 上无法以原语义通过；失败发生在 `process_one_job` 导入 validation 时，**早于**策略拒绝分支。

### 4.3 BLOCKED

无（环境可用；非基础设施阻断）。

### 4.4 NOT_RUN（本轮明确不重跑 / 不扩面）

与原始 `B4_QA_RESULTS.json` 一致、**未**在本冒烟中新执行或改判为 PASSED：

- WORKER-E2E（完整独立 Worker 子进程 + 真实 Agent）
- QUEUE-MP（多进程 file-queue claim 绝对安全）
- AGING
- RETRY-TIMEOUT / lease reclaim
- POL-02 / POL-05 / POL-06 / POL-07（原 NOT_RUN）

---

## 5. 与原始 `B4_QA_REPORT.md` 差异

| 项 | 原始 Agent B | 本轮固定提交冒烟 | 差异说明 |
| --- | --- | --- | --- |
| 测试对象 | 工作区未提交快照（HEAD=`8e3f0a6` + dirty） | 干净 `9c20626` worktree | 归档目标已钉扎；对象更“干净” |
| B4 独立 | 20 passed | 20 passed | **一致** |
| Combined | 82 passed / 0 failed（172.67s） | 81 passed / **1 failed**（179.44s） | **回归 1 例** |
| Critical/High 缺陷（B4 调度） | 无 | 无新增 B4 调度缺陷 | — |
| `platform/validation` | 工作区存在（未跟踪） | Commit 树中 **缺失** | **快照不一致主因** |
| B4 产品树 vs `9c20626` | （当时未提交） | 主仓 B4 路径相对 pin **无 diff** | B4 实现与归档提交一致 |

### 差异影响评估

1. **B4 Assignment 调度核心（独立 20）**：与归档提交一致，冒烟 **确认**。  
2. **Combined 回归失败**：暴露 **归档提交作为“完整可运行树”不自洽**——`queue.py`（自 `f21d52c` 起）依赖未提交的 validation 包。原始 82/82 依赖脏工作区附带文件，**不能**等价于 clean `9c20626`。  
3. **不改变** B4 CONDITIONAL PASS 及 §保留条件；本失败属 **树完整性 / P0 未入库** 问题，应在后续将 validation 纳入版本或去掉硬依赖后再做 B1 钉扎冒烟。

---

## 6. 签收语句（冒烟专用）

- 在固定 Commit `9c20626` 的干净树上：**B4 独立 QA CONFIRMED（20/20）**。  
- **Combined 冒烟 = REGRESSION（81/82）**，失败用例为 B1 `test_b11_worker_claim_reauth_after_revoke`，原因为缺失 `issue_fix_bot.platform.validation`（未进入该 Commit）。  
- **不**据此将 B4 改为 FAIL；**不**改写 CONDITIONAL PASS；**不**声称跨进程 Queue / Worker E2E / aging 已解决。
