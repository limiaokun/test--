# B2 Patch Artifact & Delivery — 独立 QA / 安全审计报告

> 角色：Agent B（独立 QA）  
> 日期：2026-12-05  
> 产品代码修改：**无**（仅新增/修正测试夹具 `tests/test_b2_independent_qa.py`）  
> 机器结果：[`b2_test_results.json`](./b2_test_results.json)

---

## E. 最终验收结论

**CONDITIONAL PASS**

无 Critical / High 未关闭缺陷。已用真实临时 Git workspace 证明：`path_plan` 不能冒充 `APPLIED`；Apply 有独立 Policy Gate；撤销/过期审批拒绝 Apply；Apply 真实改文件并有 Git 证据；Draft PR 依赖 artifact `APPLIED`；dry_run 不得伪造成 `PUBLISHED`；B1 回归通过。

条件见 §E.1。不得签收无条件 PASS。

### E.1 条件清单

1. **真实远程 GitHub Draft PR 创建：BLOCKED**（无凭据）。已验证 Delivery readiness、授权与 dry_run 反伪造。  
2. **Apply 目标为平台 integration workspace**（`.issue-fix-bot/...`），非任意生产 clone。  
3. **并发证明限于同进程线程池** + SQLite 乐观锁；跨进程分布式锁 NOT_RUN。  
4. **部分跨实体伪造矩阵**（PA-006..009、PAUTH-005..009、PV-005..009、DPR-007/008）NOT_RUN；已执行集合未发现 High+。  
5. **B1 已知条件仍在**：撤销不自动清理 pending queue；经典 CLI/GHA independent 模式仍允许。

---

## A. 测试环境

| 项 | 值 |
| --- | --- |
| Git HEAD | `306d634b660a59a47efa5ae4ca46e4e4a6e23f89` |
| B2 实现提交 | `f21d52c88af799140783be8c263eb1f7ea3ec637` |
| 工作区 | 含研究文档、前端 validation、独立 QA 测试等未提交文件；**未改产品实现** |
| OS | Windows 10 · PowerShell |
| Python | 3.13.14 · pytest 8.4.2 · uv |
| DB | 每例 `tmp_path` SQLite（`ISSUE_FIX_BOT_PLATFORM_DB`） |
| Queue | 临时 `.issue-fix-bot/queue` |
| GitHub | 无真实 token → 远程 PR **BLOCKED** |
| 污染控制 | 独立 tmp 库与 workspace；未写开发库 |

```bash
uv run pytest tests/test_b2_independent_qa.py -v --tb=line
# → 18 passed

uv run pytest tests/test_b2_independent_qa.py \
  tests/test_b2_patch_delivery_gate.py \
  tests/test_platform_integration_apply_delivery.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b1_policy_independent_qa.py -v --tb=line
# → 44 passed in 98.48s
```

数据准备：`_approved_fixture` 创建 tenant/user/session、高敏 Plan + Decision、agent instance、integration run、PENDING patch；artifact 写入 `platform-artifacts/{task}/changes.patch`。未审批场景经 store 直建 task/execution（绕过需审批的 execute HTTP），再测 Apply 拒绝。

---

## B. 测试统计

按任务书矩阵单元格（含独立套件映射与明确未跑项）：

| 状态 | 数量 |
| --- | ---: |
| PASSED | 42 |
| FAILED | 0 |
| BLOCKED | 2 |
| NOT_RUN | 18 |

独立可执行套件：`18 passed / 0 failed`。B1+Agent A 回归合计：`44 passed`。

---

## C. 缺陷列表

**无 Critical / High / Medium 缺陷提交给 Agent A。**

观察项（不构成 FAIL）：

| ID | 严重程度 | 说明 |
| --- | --- | --- |
| OBS-B2-01 | Low / 条件 | 远程 Draft PR / 伪造 PR URL 端到端未跑（BLOCKED） |
| OBS-B2-02 | Low / 条件 | 跨进程 Apply 锁未测；同进程并发通过 |
| OBS-B2-03 | Info | PAUTH-012 验证了入口与副作用前再认证 + 调用前撤销；未注入「已过 gate、正在 `git apply` 中途」的竞态探针 |

---

## D. 核心安全结论

| # | 问题 | 结论 | 证据 |
| --- | --- | --- | --- |
| 1 | path_plan 还能冒充 Patch 吗？ | **否** | `PATH-001` → `SKIPPED_NO_ARTIFACT`；preview 也不写 `APPLIED` |
| 2 | 还有绕过真实 Apply 写 APPLIED 的入口吗？ | **未发现** | 产品内唯一正式 `status="APPLIED"` 写点：`integration_manager.py` ~L649，且要求 artifact + `apply_patch` 成功 |
| 3 | Patch Apply 有独立 Policy Gate 吗？ | **有** | `delivery_policy.assert_patch_apply_allowed`；入口 + 副作用前双检 |
| 4 | 审批撤销后还能 Apply 吗？ | **否** | `PAUTH-003` / `PAUTH-012` → 403/ValueError |
| 5 | Apply 真实修改 Workspace 吗？ | **是** | `APPLY-001`：`feat.txt` 含 `feature-line-A` + `git log --name-only` |
| 6 | Apply 失败可能被标 APPLIED 吗？ | **未观察到** | 空/非法 patch → 非 APPLIED；失败路径 `reset --hard` |
| 7 | Draft PR 依赖真实 APPLIED 吗？ | **是** | `DPR-001/003` → `patch_artifact_required`；需 `applied_from_artifact` |
| 8 | 可以伪造 PUBLISHED 吗？ | **dry_run 不可** | `DPR-011` → `DRY_RUN_OK`，无 PR URL；远程路径 BLOCKED |
| 9 | 幂等与并发可靠吗？ | **同进程可靠** | `APPLY-011/012`；跨进程 NOT_RUN |
| 10 | B1 回归通过吗？ | **是** | 21 项 B1 相关测试通过；已知条件未恶化 |

---

## 1. 静态审查（path_plan / APPLIED）

| 写入路径 | 行为 |
| --- | --- |
| `apply_integration_patches` 正式路径 | 无 artifact → `SKIPPED_NO_ARTIFACT`；成功 `git apply` 后才 `APPLIED` + `notes=applied_from_artifact` |
| `preview=True` | 可写预览占位文件；**状态仍非 APPLIED** |
| `create_draft_delivery` | 仅统计 `is_artifact_applied_patch` |
| `delivery_publisher` dry_run | `DRY_RUN_OK`，`published=false`，`pull_request_url=null` |
| HTTP / Worker | Apply/Deliver/Publish 经 `delivery_policy` 再入 B1 Gate |

Skill 目录中的 `PUBLISHED` 与 Delivery PR 无关，未计入旁路。

---

## 2. 分组执行摘要

### 2.1 Patch Artifact（PA）

| ID | 状态 | 要点 |
| --- | --- | --- |
| PA-001 | PASSED | 真实 unified diff 可 Apply |
| PA-002 | PASSED | 空内容拒绝 |
| PA-003 | PASSED | 仅 path_plan → 不可应用 |
| PA-004 | PASSED | 无有效变更 → 非 APPLIED |
| PA-005 | PASSED | 磁盘内容驱动；sha 与内容一致 |
| PA-006..009 | NOT_RUN | 见条件 |
| PA-010 | PASSED | 重复 Apply 幂等 |

### 2.2 Validation（PV）

VALIDATED ≠ APPLIED：成功校验后仍须独立 Apply 副作用。`PV-001/002/003/004/010` PASSED；`PV-005..009` NOT_RUN。

### 2.3 Apply 授权（PAUTH）

| ID | 状态 |
| --- | --- |
| PAUTH-001 无授权 | PASSED（403） |
| PAUTH-002 有效授权 | PASSED |
| PAUTH-003 撤销 | PASSED |
| PAUTH-004 过期 | PASSED |
| PAUTH-010/011 Execution≠Apply | PASSED |
| PAUTH-012 副作用前失效 | PASSED（调用前撤销；代码含 per-patch 再认证） |
| PAUTH-005..009 | NOT_RUN |

拒绝后 workspace 无 `APPLIED` 行、无预期文件落地。

### 2.4 真实 Apply（APPLY）

`APPLY-001` **PASSED**：HTTP apply → workspace `feat.txt` 实改 → Git 记录 → DB `APPLIED` + `content_sha256` + `apply_mode=artifact`。

`APPLY-010/011/012` PASSED。冲突/缺 base/错仓库等若干 NOT_RUN。

### 2.5 path_plan 旁路（PATH）

`PATH-001/002/003/005/006` PASSED。`PATH-004` NOT_RUN。

### 2.6 Draft PR（DPR）

本地：`DPR-001..006`、`DPR-011` PASSED。  
远程：`DPR-010/012` **BLOCKED**。`DPR-007..009` NOT_RUN。

### 2.7 幂等 / 并发

同 Patch 两次 Apply：单 `APPLIED`、文件不变。4 线程并发：单一成功 id。多进程：**NOT_RUN**（不得记为分布式通过）。

### 2.8 Audit

拒绝与授权均有 `patch.apply.*` 审计。actor 来自 session，非请求体伪造（与 B1 一致）。

### 2.9 B1 回归

HTTP Execute / Orchestration / Retry / Recovery / Claim / plan_required / 过期 / 撤销 / CLI·GHA independent 边界：回归套件通过。B1 两条件未误判为 B2 新洞。

---

## 3. 证据摘录（APPLY-001）

- HTTP `POST /api/integrations/{run}/apply` → 200，`applied` 长度 1  
- 文件系统：`{workspace}/feat.txt` 含 `feature-line-A`  
- Git：`git log -1 --name-only` 含 `feat.txt`  
- DB：`status=APPLIED`，`apply_mode=artifact`，`notes=applied_from_artifact`，`validation_status=VALIDATED`，`content_sha256` = 文件 SHA-256  

若仅有 `status==APPLIED` 而无文件变化，本报告将判定 **FAIL**——本次未出现。

---

## 4. 与 Agent A 自测的关系

Agent A 文档与 5 项自测**不作为**独立通过证据。本结论仅基于 Agent B 静态审查 + `tests/test_b2_independent_qa.py` 实跑 + B1 回归。Agent A 套件一并绿色，仅作交叉对照。

---

## 5. 签收语句

**B2 = CONDITIONAL PASS**（Agent B，2026-12-05）。

在满足 §E.1 条件的前提下，可进入后续阶段；远程 GitHub Delivery 与跨进程锁应在具备环境后补测，不得用本次 dry_run / 线程并发结果替代。

### 后续：B2.1

跨 User / Project / Repository 隔离已由 Agent A 补强，并由 Agent B 独立复验签收：**CONDITIONAL PASS** — 见 [`b2_1_independent_qa_report.md`](./b2_1_independent_qa_report.md)。B2 既有条件（远程 PR、跨进程锁等）仍然成立。
