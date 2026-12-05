# B2 / B2.1 Patch Artifact & Delivery 安全闭环 — 实现说明

> 日期：2026-12-05 · Agent A  
> 前置：B1 CONDITIONAL PASS；B2 独立 QA **CONDITIONAL PASS**（`b2_independent_qa_report.md`）  
> B2 实现提交：`f21d52c88af799140783be8c263eb1f7ea3ec637`  
> B2.1：跨 Project / Repository / Actor 隔离补强 + Apply 授权生效边界文档化  
> **本报告不替代 Agent B 独立验收**；B2.1 交付后由 Agent B 复验。

---

## 0. 安全边界总览（必读）

| 边界 | 规则 |
| --- | --- |
| Agent Execution ↔ Patch Apply | **权限分离**。Execution ALLOW **不**授权 Apply。Apply 必须再入 `assert_patch_apply_allowed`。 |
| Patch Apply ↔ Draft PR | **权限分离**。Apply 成功 **不**授权 Publish。Deliver/Publish 再入 `assert_draft_pr_publish_allowed`。 |
| Patch Artifact | 必须是真实补丁文件（`task_artifacts` + 字节 + `content_sha256`）。`path_plan` / 自然语言 **不是** Patch。 |
| VALIDATED ≠ APPLIED | Validation 成功只表示可进入 Apply；**不**写 `APPLIED`。 |
| APPLIED 证据 | 仅在 `git apply` + commit 成功后写入；`apply_mode=artifact`，`notes=applied_from_artifact`。 |
| Apply 目标 | **平台 Integration Workspace**（`.issue-fix-bot/integrations/{run}/workspace`）。 |
| Apply ≠ 生产 Clone | Apply **不会**直接修改用户生产仓库工作区或远程默认分支。 |
| 本地 Delivery vs 远程 PR | `DRAFT_READY` / `DRY_RUN_OK` = 本地就绪；`PUBLISHED` + 真实 `pull_request_url` = 远程 GitHub PR。 |
| 远程 GitHub PR | **代码路径真实存在**（需 token）；无凭据时不得宣称远程创建已验收。dry_run **禁止**伪造 `PUBLISHED`。 |
| 跨进程并发 | **未提供**分布式锁；保证范围 = 同进程 per-run 互斥 + SQLite 行级乐观锁。 |
| 跨 Project / Repo / Actor | B2.1：`delivery_policy` 校验 Plan↔Run Project、仓库绑定与 Project、Tenant 成员资格。 |

---

## 1. 旧问题如何修复（B2）

| 旧问题 | 修复 |
| --- | --- |
| 无 artifact 仍 `path_plan` → `APPLIED` | 正式 Apply **删除**占位 APPLIED；无 artifact → `SKIPPED_NO_ARTIFACT` |
| `create_draft_delivery` 只数 APPLIED | 仅 `apply_mode=artifact` / `notes=applied_from_artifact` |
| dry_run publish → 伪造 `PUBLISHED` + 假 PR URL | dry_run → `DRY_RUN_OK`，`pull_request_url=null`，`published=false` |
| Apply / Publish 无独立授权 | `delivery_policy.assert_patch_apply_allowed` / `assert_draft_pr_publish_allowed` 复用 B1 Gate |
| Quality SKIPPED 可正式发布 | `ensure_quality_for_publish(require_passed=True)`：无 command → `quality_skipped`；SKIPPED ≠ PASSED |

### 1.1 B2.1 补充修复

| 缺口（B2 QA NOT_RUN） | 修复 |
| --- | --- |
| 错误用户审批可被借用 | `actor_not_member`：非目标 Tenant 成员拒绝 Apply/Deliver |
| Plan Project ≠ Integration Project | `project_mismatch` |
| 目标仓库未绑定 / 与 Run 不一致 | `repository_mismatch` |
| 仓库绑定在其他 Project | `repository_project_mismatch` |
| HTTP body 改写仓库 | Apply 仍以 Run 行为准；body `repository` **不**改变目标（已测） |

---

## 2. Patch Artifact 真实来源

1. Agent / 任务产出写入 `task_artifacts`（`kind=patch`，文件在 `.issue-fix-bot/platform-artifacts/`）。  
2. `collect` 创建 `integration_patches` 行（`platform_task_id` 关联）。  
3. Apply 时 `_resolve_patch_file` 读取字节 → 落盘不可变副本 `integrations/{run}/patches/{id}.patch`。  
4. 计算 `content_sha256`；校验通过后 `apply_mode=artifact`，`validation_status=VALIDATED`。

`path_plan` 仅允许 `preview=true`：可写预览占位，**状态不是 APPLIED**。

---

## 3. Validation 校验内容

复用 `artifact_validate.validate_patch_artifact`：

- 文件存在 / 非空  
- unified diff 格式提示  
- 密钥扫描  
- 变更路径解析与 path policy  
- `git apply --check`（相对 integration workspace）  
- 无有效 `changed_files` → `INVALID`

B2.1 上下文隔离（Project / Repository / Actor）在 **Policy Gate** 拒绝，等价于该 Patch 对错误上下文不可应用（不会进入 APPLIED）。

成功只意味着可进入 Apply，**不**直接写 APPLIED。

---

## 4. Apply 执行过程

1. **Apply 入口授权**（含 B2.1 隔离 + B1 Plan/Decision）  
2. 进程内 per-run 锁 + patch `PENDING→VALIDATING` 乐观锁  
3. 准备 / 复用 integration workspace  
4. 校验 artifact / validation  
5. **副作用前再次授权**（隔离 + Plan/Decision）  
6. 校验 content SHA 未变  
7. `apply_patch` → commit → `APPLIED`  
8. 失败 → `APPLY_FAILED` / `INVALID` / `SKIPPED_NO_ARTIFACT` / `REJECTED`，workspace `reset --hard`

---

## 5. Apply 授权生效边界（B2.1 明确语义）

**不声称** Apply 具有事务级「授权 + 文件系统」原子性。

| # | 检查点 | 代码位置 | 语义 |
| --- | --- | --- | --- |
| 1 | Apply **入口**授权 | `apply_integration_patches` → `assert_patch_apply_allowed`（锁外） | 无有效审批 / 隔离失败则**不进入** apply 锁与 workspace 副作用 |
| 2 | 每条 Patch **副作用前**再授权 | `_apply_integration_patches_locked` 在 `apply_patch(...)` 之前再次 `assert_patch_apply_allowed` | 缩短「入口通过 → git apply」窗口；撤销后可在下一条 patch 前拒绝 |
| 3 | 授权与文件副作用之间的窗口 | 入口通过后至 `apply_patch` 调用前 | 存在短暂 TOCTOU；靠二次检查缓解，**不是** OS 事务 |
| 4 | Apply **开始前**撤销 | 入口或二次检查 → DENY（`decision_revoked` / `plan_not_executable` / `approval_required`） | Workspace 保持无 APPLIED 副作用 |
| 5 | Apply **已开始后**撤销 | 当前 patch 若已越过二次检查并进入 `git apply`，**不能中断**正在进行的文件系统调用；该 patch 可能完成。下一次 Apply 调用 / 下一条 patch 的二次检查会拒绝。 | **授权生效边界 = 每次即将执行 `git apply` 前的二次 Gate 通过时刻** |
| 6 | Apply 失败恢复 | `PatchError` / `OSError` → `reset --hard` + `clean -fd`；状态 `APPLY_FAILED` / `INVALID`；**不得**保留成功 `APPLIED` | 乐观锁竞争失败则回滚刚提交的 commit |

### 5.1 授权生效边界一句话

> 一次 Patch 的授权在「即将调用 `apply_patch` 前的二次 `assert_patch_apply_allowed` 成功」时生效；系统不保证在该调用进行中途撤销能中止内核级文件写入。

---

## 6. Policy 授权边界

| 操作 | 函数 | 说明 |
| --- | --- | --- |
| Agent 执行 | B1 `assert_execution_allowed` | 不变 |
| Patch Apply | `assert_patch_apply_allowed` | 隔离 + 再入 B1；审计 `patch.apply.*` |
| Draft PR / Deliver / Publish | `assert_draft_pr_publish_allowed` | 隔离 + 再入 B1；审计 `delivery.publish.*` |

三者**不**互相继承成功结果。

B2.1 隔离错误码：

- `actor_not_member`
- `project_mismatch`
- `repository_mismatch`
- `repository_project_mismatch`
- `plan_run_mismatch`

---

## 7. Draft PR 前置条件

- 至少一条 artifact `APPLIED`  
- Delivery `applied_from_artifact=true`  
- Publish 再验 Policy + artifact + 隔离  
- 正式 publish：quality **PASSED**（未配置 test_command → `quality_skipped`）  
- dry_run：可读性检查，状态 `DRY_RUN_OK`，**不是** `PUBLISHED`

---

## 8. 幂等与并发

- 已 `APPLIED` 的 artifact patch：幂等返回  
- patch 行 `expected_status` 乐观更新  
- 同进程同 `integration_run` Apply 互斥锁  
- Delivery：同 integration 已有 DRAFT_READY/PUBLISHED/DRY_RUN_OK 且 artifact 标记则复用  
- Publish：已有真实 GitHub URL 的 `PUBLISHED` 幂等返回  
- **跨进程**：无分布式锁（已知限制）

---

## 9. 真实能力 vs Stub / 已知限制

| 能力 | 状态 |
| --- | --- |
| 切断 path_plan→APPLIED | **真实** |
| Integration workspace `git apply` | **真实**（平台工作区，非生产 clone） |
| Draft PR dry_run | **真实就绪检查**；不写远程 |
| Draft PR 远程创建 | **真实代码路径**（需 GitHub token）；无凭据时远程验收 BLOCKED |
| 跨 Project / Repo / Actor 隔离 | **B2.1 真实 Gate** |
| Gate↔Enqueue 原子性 | **未做**（B1 条件接受） |
| Decision 撤销级联清 pending patch | **未做** |
| Apply 中途撤销中断 `git apply` | **未做**（见 §5 生效边界） |
| 跨进程 Apply 分布式锁 | **未做** |

### 后续计划（建议）

1. 具备 GitHub 凭据后补远程 Draft PR 端到端（Agent B：DPR-010/012）。  
2. 评估跨进程 Apply 锁（文件锁 / DB lease）。  
3. 可选：撤销 Decision 时标记相关 PENDING patch 为 `REJECTED`。  

---

## 10. 变更文件清单

### B2

- `issue_fix_bot/platform/integration_manager.py`  
- `issue_fix_bot/platform/delivery_publisher.py`  
- `issue_fix_bot/platform/delivery_policy.py`  
- `issue_fix_bot/platform/quality_manager.py`  
- `issue_fix_bot/platform/http_api.py`  
- `issue_fix_bot/platform/store.py` / `db.py`  
- `tests/test_platform_integration_apply_delivery.py`  
- `tests/test_b2_patch_delivery_gate.py`  

### B2.1

- `issue_fix_bot/platform/delivery_policy.py` — Project/Repo/Actor 隔离  
- `issue_fix_bot/platform/store.py` — `user_is_tenant_member` / `get_repository_binding`  
- `issue_fix_bot/platform/execution_policy.py` — HTTP 错误码映射  
- `issue_fix_bot/platform/http_api.py` — apply/deliver/publish 错误码  
- `tests/test_b2_1_isolation_gate.py` — PAUTH-005/006/007、PV-005/006、DPR-007/008  
- 本文档更新  

---

## 11. 测试结果（Agent A）

```text
uv run pytest tests/test_b2_1_isolation_gate.py \
  tests/test_b2_patch_delivery_gate.py \
  tests/test_platform_integration_apply_delivery.py \
  tests/test_b2_independent_qa.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b1_policy_independent_qa.py -v --tb=line
# → 51 passed (exit 0)
```

| 套件 | 结果 |
| --- | --- |
| B2.1 isolation | 7 passed |
| B2 gate + apply/delivery | 5 passed |
| B2 independent QA（回归） | 18 passed |
| B1 policy + independent | 21 passed |

Agent A 自测 **不能**替代 Agent B 对 B2.1 的独立复验。

---

## 12. 交付给 Agent B

请独立复验至少：

- PAUTH-005 / 006 / 007  
- PV-005 / 006  
- DPR-007 / 008  
- 拒绝后 Workspace 无 `feat.txt` 落地、无 `APPLIED`  
- 拒绝有 `patch.apply.denied` / `delivery.publish.denied` Audit  
- B1 / B2 核心回归未回退  
- 确认文档 §5 授权生效边界表述与代码一致（不得要求未实现的事务原子性）
