# P0 Validation 版本完整性 — 根因与修复

> 角色：Agent A（Developer）  
> 日期：2026-12-05  
> 触发：[`B4_PINNED_COMMIT_SMOKE_REPORT.md`](./B4_PINNED_COMMIT_SMOKE_REPORT.md) Combined REGRESSION  
> **不修改** B4 CONDITIONAL PASS 归档结论

---

## 1. 调查结论

| 问题 | 结论 |
| --- | --- |
| `issue_fix_bot/platform/validation/` 是什么 | **P0 Validation Center** 产品实现（套件/用例/运行/证据/Runner）；已有 `P0_SIGNOFF.md` CONDITIONAL PASS，但代码此前**从未入库** |
| 为何 `queue.py` 依赖它 | `process_one_job` 在 B1/B2 合入（`f21d52c`）时增加了对 `validation.runner.is_validation_job` / `process_validation_job` 的**无条件导入**，以便同一 Worker 消费 `source=validation_runner` 任务 |
| Git 历史是否有正式提交 | **`git log -- validation/**` 为空**；`f21d52c` 只改了 `queue.py`，未带上模块本身 |
| DB / 迁移 | `test_suites` / `test_cases` / `test_runs` / … 已在已提交的 `platform/db.py` `SCHEMA`（`CREATE TABLE IF NOT EXISTS`）中；**无额外未提交迁移阻塞 Worker 导入** |
| 其它硬依赖 | `http_api.py` 已对 `/api/validation` 调用 `validation.http_routes`（同样依赖未入库包） |
| 未提交连带物 | 前端 `frontend/.../validation/`、P0 scripts — **非** Worker claim 路径必需；本修复不纳入（避免混入无关 UI） |

失败链（干净 `9c20626`）：

```text
process_one_job
  → import validation.runner   # ModuleNotFoundError
  → 从未到达 B1 claim-time authorize_platform_job_payload
```

原始 Combined 82/82 依赖**脏工作区**里未跟踪的 validation 目录，故不能证明干净提交等价。

---

## 2. 方案选择

**方案 A：纳入正式版本**（采用）

Validation 是 Worker / HTTP 已接线的必需产品模块，不是测试附属物。补齐入库后：

- 干净 Checkout 可 `import issue_fix_bot.platform.validation.runner`
- Claim-time Policy 再鉴权可正常执行
- 撤销 Decision 后仍由 Gate 拒绝（不放宽断言）

**不采用方案 B**：用 ImportError 吞掉或跳过导入会掩盖版本残缺，并破坏 Validation 入队路径。

**未改动：** B4 Assignment 调度业务逻辑；B1 Gate 语义；B4 归档结论。

---

## 3. 修复文件清单

| 路径 | 说明 |
| --- | --- |
| `issue_fix_bot/platform/validation/__init__.py` | 包入口 |
| `issue_fix_bot/platform/validation/models.py` | 行模型 |
| `issue_fix_bot/platform/validation/registry.py` | 用例注册 |
| `issue_fix_bot/platform/validation/persistence.py` | SQLite 持久化 |
| `issue_fix_bot/platform/validation/runner.py` | Worker 入口 `is_validation_job` / `process_validation_job` |
| `issue_fix_bot/platform/validation/run_manager.py` | 入队 / 环境评估 |
| `issue_fix_bot/platform/validation/http_routes.py` | `/api/validation*` |
| `issue_fix_bot/platform/validation/builtin_suites/*` | smoke / demo 内置套件 |
| `tests/test_platform_validation_p0.py` | P0 模块回归（证明包可加载且行为完整） |
| `docs/research/P0_VALIDATION_TREE_COMPLETENESS.md` | 本文 |

**有意未纳入本提交：** Validation 前端页面、P0 probe scripts、B3/B5。

---

## 4. Git Commit SHA

| 项 | 值 |
| --- | --- |
| P0 树完整性修复 | `0399299a149b2c083d98b8856436b559720cac6e` |
| 父提交（含 B4 归档） | `41552e969a0ba3e812d8ee40cef89b7301ec11c3` |
| B4 实现归档 | `9c20626df272ba0bfc50892b50e29f67dbbf9d61` |

---

## 5. 干净 Worktree 测试记录

| 项 | 值 |
| --- | --- |
| Worktree | `%TEMP%\p0-validation-smoke` @ `0399299` |
| 工作区 | 干净（detached HEAD） |
| Python / pytest | 3.13.14 / 8.4.2 |

### 5.1 命令

```text
# Phase 1：B11 + B1/B4/B2/B2.1 独立 + P0 validation 单测
pytest tests/test_platform_policy_execution_gate.py::test_b11_worker_claim_reauth_after_revoke \
  tests/test_b1_policy_independent_qa.py \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py \
  tests/test_platform_validation_p0.py -v --tb=line
# → 67 passed in 145.63s

# Phase 2：原始 Combined 文件列表（与 B4_QA_REPORT 一致）
pytest tests/test_b4_assignment_scheduler.py \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py \
  tests/test_b1_policy_independent_qa.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py -v --tb=line
# → 82 passed in ~175s
```

### 5.2 PASSED / FAILED / BLOCKED / NOT_RUN 矩阵

| ID | 场景 | 状态 | 证据 |
| --- | --- | --- | --- |
| IMPORT | 干净树 `import validation.runner` | PASSED | worktree 即时 import |
| B11 | Claim-time re-auth after revoke | PASSED | phase1 首条；error 为 policy/plan/decision 语义（非 ModuleNotFoundError） |
| B1-IND | B1 独立 QA | PASSED | 6 passed（phase1） |
| B4-IND | B4 独立 QA（含并发/隔离） | PASSED | 20 passed（phase1） |
| B2-IND | B2 独立 QA | PASSED | 18 passed（phase1） |
| B2.1-IND | B2.1 独立 + isolation gate | PASSED | 13 passed（phase1） |
| P0-UT | `test_platform_validation_p0` | PASSED | 9 passed（phase1） |
| COMBINED | 原始 Combined 82 项 | PASSED | **82 passed / 0 failed** |
| FE-VAL | Validation 前端入库 | NOT_RUN | 有意未纳入本提交 |
| B4-ARCH | 改写 B4 CONDITIONAL PASS | NOT_RUN | **禁止**；未改归档结论 |

**FAILED / BLOCKED：** 无。

---

## 6. 交给 Agent B

请在 Commit `0399299a149b2c083d98b8856436b559720cac6e` 的干净 Worktree 上独立复验至少：

1. `test_b11_worker_claim_reauth_after_revoke`
2. 原始 Combined 文件列表

确认不再出现 `ModuleNotFoundError: issue_fix_bot.platform.validation`，且撤销 Decision 后 Gate 拒绝语义保持。
