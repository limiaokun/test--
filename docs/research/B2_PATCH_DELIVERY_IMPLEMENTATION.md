# B2 Patch Artifact & Delivery 安全闭环 — 实现说明

> 日期：2026-12-05 · Agent A  
> 前置：B1 CONDITIONAL PASS（`B1_POLICY_SIGNOFF.md`）  
> 现状分析：`B2_STATUS_ANALYSIS.md`  
> Git Commit：`f21d52c88af799140783be8c263eb1f7ea3ec637`  
> **本报告不宣称 B2 验收通过**；交付独立 QA（Agent B）。

---

## 1. 旧问题如何修复

| 旧问题 | 修复 |
| --- | --- |
| 无 artifact 仍 `path_plan` → `APPLIED` | 正式 Apply **删除**占位 APPLIED；无 artifact → `SKIPPED_NO_ARTIFACT` |
| `create_draft_delivery` 只数 APPLIED | 仅 `apply_mode=artifact` / `notes=applied_from_artifact` |
| dry_run publish → 伪造 `PUBLISHED` + 假 PR URL | dry_run → `DRY_RUN_OK`，`pull_request_url=null`，`published=false` |
| Apply / Publish 无独立授权 | `delivery_policy.assert_patch_apply_allowed` / `assert_draft_pr_publish_allowed` 复用 B1 Gate |
| Quality SKIPPED 可正式发布 | `ensure_quality_for_publish(require_passed=True)`：无 command → `quality_skipped`；SKIPPED ≠ PASSED |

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

成功只意味着可进入 Apply，**不**直接写 APPLIED。

---

## 4. Apply 执行过程

1. **Apply 授权**（Plan/Decision，独立于 Execution ALLOW）  
2. 进程内 per-run 锁 + patch `PENDING→VALIDATING` 乐观锁  
3. 准备 / 复用 integration workspace（真实 `git apply` + commit）  
4. 副作用前 **再次**授权  
5. 校验 content SHA 未变  
6. `apply_patch` → commit → `APPLIED`  
7. 失败 → `APPLY_FAILED` / `INVALID` / `SKIPPED_NO_ARTIFACT`，workspace `reset --hard`

---

## 5. Policy 授权边界

| 操作 | 函数 | 说明 |
| --- | --- | --- |
| Agent 执行 | B1 `assert_execution_allowed` | 不变 |
| Patch Apply | `assert_patch_apply_allowed` | 再入 B1；审计 `patch.apply.*` |
| Draft PR / Deliver / Publish | `assert_draft_pr_publish_allowed` | 再入 B1；审计 `delivery.publish.*` |

三者**不**互相继承成功结果。撤销 Decision 后 Apply / Deliver 拒绝。

---

## 6. Draft PR 前置条件

- 至少一条 artifact `APPLIED`  
- Delivery `applied_from_artifact=true`  
- Publish 再验 Policy + artifact  
- 正式 publish：quality **PASSED**（未配置 test_command → `quality_skipped`）  
- dry_run：可读性检查，状态 `DRY_RUN_OK`，**不是** `PUBLISHED`

---

## 7. 幂等与并发

- 已 `APPLIED` 的 artifact patch：幂等返回  
- patch 行 `expected_status` 乐观更新  
- 同进程同 `integration_run` Apply 互斥锁  
- Delivery：同 integration 已有 DRAFT_READY/PUBLISHED/DRY_RUN_OK 且 artifact 标记则复用  
- Publish：已有真实 GitHub URL 的 `PUBLISHED` 幂等返回  

---

## 8. 真实能力 vs Stub

| 能力 | 状态 |
| --- | --- |
| 切断 path_plan→APPLIED | **真实** |
| Integration workspace `git apply` | **真实**（平台工作区，非目标仓库生产 clone） |
| Draft PR dry_run | **真实就绪检查**；不写远程 |
| Draft PR 远程创建 | **真实代码路径**（需 GitHub token）；本批测试未联远程 |
| Gate↔Enqueue 原子性 | **未做**（B1 条件接受；Apply 在副作用前再验） |
| Decision 撤销级联清 pending patch | **未做** |
| 跨进程 Apply 分布式锁 | **未做**（SQLite 乐观锁 + 进程内锁） |

---

## 9. 变更文件清单

- `issue_fix_bot/platform/integration_manager.py`  
- `issue_fix_bot/platform/delivery_publisher.py`  
- `issue_fix_bot/platform/delivery_policy.py`（新）  
- `issue_fix_bot/platform/quality_manager.py`  
- `issue_fix_bot/platform/http_api.py`  
- `issue_fix_bot/platform/store.py` / `db.py`  
- `tests/test_platform_integration_apply_delivery.py`  
- `tests/test_b2_patch_delivery_gate.py`（新）  
- `docs/research/B2_STATUS_ANALYSIS.md`  
- `docs/research/B2_PATCH_DELIVERY_IMPLEMENTATION.md`  

---

## 10. 测试结果（Agent A）

```text
uv run pytest tests/test_b2_patch_delivery_gate.py \
  tests/test_platform_integration_apply_delivery.py \
  tests/test_platform_policy_execution_gate.py -q
# → 20 passed (exit 0)

# 另含 B1 独立 QA 时：
# tests/test_b1_policy_independent_qa.py 一并回归通过
```

---

## 11. 已知限制

1. Apply 目标是平台 integration workspace，不是直接改远程默认分支工作区。  
2. 正式 publish 在无 `test_command` 时硬拒绝（`quality_skipped`）——有意收紧。  
3. 不宣称 B2 QA PASS。  
4. 未削弱 B1 负向测试。  
