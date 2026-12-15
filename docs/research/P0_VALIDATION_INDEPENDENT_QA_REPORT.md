# P0 Validation 修复 — 独立 QA 报告

> 角色：Agent B（独立 QA）  
> 日期：2026-12-05  
> 产品代码修改：**无**  
> 测试对象 Commit：`0399299a149b2c083d98b8856436b559720cac6e`  
> 前置回归：[`B4_PINNED_COMMIT_SMOKE_REPORT.md`](./B4_PINNED_COMMIT_SMOKE_REPORT.md) Combined REGRESSION（缺 `validation` 包）  
> **未改写** B4 CONDITIONAL PASS / Known Limitations

---

## 最终判断

**CONFIRMED**

在干净独立 Git Worktree（detached `0399299`）上独立复验（含二次重跑）：

- `issue_fix_bot.platform.validation.runner` **可导入**
- `test_b11_worker_claim_reauth_after_revoke` **PASSED**，失败语义为 **`plan_not_executable`**（非 `ModuleNotFoundError`）
- B1 / B4 / B2 / B2.1 独立 QA **PASSED**
- 原始 Combined 文件列表 **82 passed / 0 failed**
- `queue.py` **无** ImportError 吞掉放行路径
- B11 断言仍要求 policy / plan / decision 语义，**未见**为过测试而弱化

---

## 1. 测试对象与工作区

| 项 | 值 |
| --- | --- |
| 目标 SHA | `0399299a149b2c083d98b8856436b559720cac6e` |
| 父提交 | `41552e969a0ba3e812d8ee40cef89b7301ec11c3` |
| 主仓 HEAD（复验时） | `c621cd4`（仅文档矩阵回写；**未**作为执行树） |
| 主仓工作区 | **脏**（未用于执行） |
| 执行树（本轮） | `%TEMP%\p0-val-ind-qa-rerun-225917` |
| 执行前 `git status --porcelain` | **空** |
| Python / pytest | 3.13.14 / 8.4.2（主仓 `.venv`） |

与 Agent A 声称修复 SHA：**一致**。

---

## 2. 执行命令与结果

```text
git worktree add %TEMP%\p0-val-ind-qa-rerun-225917 0399299a149b2c083d98b8856436b559720cac6e
cd %TEMP%\p0-val-ind-qa-rerun-225917

python -c "from issue_fix_bot.platform.validation.runner import is_validation_job, process_validation_job"
# → IMPORT_OK

pytest tests/test_platform_policy_execution_gate.py::test_b11_worker_claim_reauth_after_revoke -v --tb=line
# → 1 passed

# Phase1
pytest ...B11 + B1 + B4×3 + B2 + B2.1×2 + test_platform_validation_p0.py -v --tb=line
# → 67 passed in 145.65s

# Combined（与 B4_QA_REPORT 相同列表）
pytest tests/test_b4_assignment_scheduler.py \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py \
  tests/test_b1_policy_independent_qa.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py -v --tb=line
# → 82 passed in 177.58s
```

撤销 Decision 后独立探针：`JOB failed plan_not_executable`（`ModuleNotFoundError` 未出现）。

---

## 3. 结果矩阵

| ID | 场景 | 状态 | 证据 |
| --- | --- | --- | --- |
| WT-CLEAN | Worktree 干净检出 | PASSED | porcelain 空；HEAD=`0399299` |
| IMPORT | `validation.runner` 导入 | PASSED | `IMPORT_OK` |
| B11 | Claim 后再鉴权（撤销后） | PASSED | pytest 1 passed；探针 `last_error=plan_not_executable` |
| B1-IND | B1 独立 QA | PASSED | 6 passed（phase1） |
| B4-IND | B4 独立 QA | PASSED | 20 passed（phase1） |
| B2-IND | B2 独立 QA | PASSED | 18 passed（phase1） |
| B2.1-IND | B2.1 独立 + isolation | PASSED | 13 passed（phase1） |
| P0-UT | `test_platform_validation_p0` | PASSED | 9 passed（phase1） |
| COMBINED | 原始 Combined 82 | PASSED | **82 passed / 0 failed** |
| SEC-IMPORT | 缺失模块时无吞错放行 | PASSED | 硬导入；导入片段无 `except ImportError` |
| SEC-ASSERT | B11 断言未弱化 | PASSED | 仍要求 plan/policy/decision 语义 |
| FE-VAL | Validation 前端入库 | NOT_RUN | 有意不在本 Commit |
| B4-REOPEN | 重开 B4 Known Limitations | NOT_RUN | **禁止**；本报告不扩大范围 |

**FAILED / BLOCKED：** 无。

---

## 4. 核心安全验证

| 检查 | 结论 |
| --- | --- |
| Worker Claim 后 Policy Gate | **仍生效** — B11 + gate 套件通过 |
| Decision 撤销后拒绝执行 | **是** — `failed` + `plan_not_executable` |
| 绕过 Gate 的兼容路径 | **未发现** |
| Validation 缺失不安全放行 | **否** — 模块已入库；导入为硬依赖 |
| 修改断言规避 | **否** |

相对 `9c20626` Combined REGRESSION：缺包导致无法到达 Gate 的问题在 `0399299` **已消除**。

---

## 5. 与 B4 结论的关系

| 项 | 本报告立场 |
| --- | --- |
| B4 CONDITIONAL PASS | **不改写** |
| B4 Known Limitations | **不重新验收** |
| 本报告范围 | 仅验证 P0 Validation 树完整性修复是否让干净提交上的 Combined/B11 恢复 |

---

## 6. 签收语句

**P0 Validation 树完整性修复 = CONFIRMED**（Agent B，干净 Worktree @ `0399299`，含二次重跑）。

Combined 82/82 与 B11 policy 拒绝证据成立；不得据此宣称 B4 无条件 PASS 或跨进程 Queue 安全已解决。
