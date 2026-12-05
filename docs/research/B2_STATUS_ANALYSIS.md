# B2 开发前现状分析（Patch / Delivery）

> 日期：2026-12-05 · Agent A · 前置：B1 CONDITIONAL PASS（`B1_POLICY_SIGNOFF.md`）  
> 依据：`P1_IMPLEMENTATION_PLAN.md` Batch 2、源码核验、`integration_manager` / `delivery_publisher`  
> **本文件仅分析；不宣称 B2 已完成。**

---

## 1. Patch Artifact 数据结构（当前）

| 层 | 表 / 对象 | 关键字段 | 缺口 |
| --- | --- | --- | --- |
| 任务产物 | `task_artifacts` | `task_id`, `kind`（含 `patch`）, `path`, `bytes` | 无内容 SHA；可 upsert 覆盖；与 Integration Patch 松耦合 |
| 集成补丁行 | `integration_patches` | `id`, `integration_run_id`, `agent_execution_id`, `platform_task_id`, `patch_ref`（常=task_id）, `status`（PENDING/REJECTED/APPLIED/SKIPPED）, `notes`, `conflict_paths_json` | **无** content / content_sha256 / base_sha / 文件变更统计 / `apply_mode` / 不可变内容引用 |
| 校验器 | `artifact_validate.validate_patch_artifact` | 文件级：非空、格式、密钥扫描、base commit、路径策略、可 apply 探测 | **未接入**平台 Integration Apply 主路径 |
| CLI Patch | `issue_fix_bot/patch.py` | `apply_patch`、禁止路径 | 平台 path_plan 旁路不经完整校验 |

结论：平台「Patch」今天主要是 **Integration 行 + 可选 task artifact 文件**，不是带哈希与不可变内容的一等 Artifact。

---

## 2. Patch Apply 调用入口

| 入口 | 位置 | 行为 |
| --- | --- | --- |
| HTTP | `POST /api/integrations/{id}/apply` → `http_api.py` → `apply_integration_patches` | 登录会话；**无**独立 Patch Apply Policy |
| 服务 | `integration_manager.apply_integration_patches` | 直接副作用到 integration workspace |
| CLI | `patch.apply_patch` / publisher 路径 | 经典 CLI；与平台 Integration 分离 |

无 Worker 专属 Apply 队列；Apply 为同步 API。

---

## 3. APPLIED 写入位置

**唯一产品写入点：** `integration_manager.apply_integration_patches` → `store.update_integration_patch_status(..., status="APPLIED")`。

两条成功分支：

1. 有 `kind=patch` artifact → `apply_patch` → `notes=applied_from_artifact` → **APPLIED**  
2. **无 artifact** → 按 plan `affected_paths` 写占位文件 + marker → `notes=path_plan_validated_no_artifact` → **仍 APPLIED** ← **B2 必须切断**

读取方：`create_draft_delivery` 仅 `status == "APPLIED"` 计数，不区分来源。

---

## 4. Draft PR 创建入口

| 步骤 | 函数 / API | 问题 |
| --- | --- | --- |
| Delivery 记录 | `POST .../deliver` → `create_draft_delivery` | 只要有 APPLIED；可含 path_plan；直接 `DRAFT_READY` + `ready_for_draft_pr=true` |
| 发布 | `POST /api/deliveries/{id}/publish` → `publish_delivery` | 不要求 `applied_from_artifact`；**dry_run 写入 `PUBLISHED` + 伪造 PR URL** |
| Quality | `ensure_quality_for_publish` | 无 `test_command` 直接放行；`SKIPPED` 视为可 publish |

真实 GitHub Draft PR：非 dry_run 且有 token 时 `repo.create_pull(..., draft=True)`。

---

## 5. `path_plan` 用途与引用

| 位置 | 用途 |
| --- | --- |
| `integration_manager.py` L401–431 | **唯一运行时实现**：无 artifact 时占位 apply 并 APPLIED |
| 研究文档 / 验收矩阵 | 标记为高危缺口（P1-E2E-008b） |
| 测试 `test_platform_integration_apply_delivery.py` | 当前正向流依赖无真实 patch 仍 apply+deliver |

无其它 Python 模块定义 `path_plan` 类型；实质为 **notes/mode 字符串降级路径**。

---

## 6. Policy Gate 与上述操作的关系

| 操作 | B1 Gate？ |
| --- | --- |
| Agent Execute / Retry / Recover / Worker claim | **有**（`execution_policy.assert_execution_allowed`） |
| Integration collect / apply | **无** |
| create_draft_delivery / publish_delivery | **无** |
| Quality | **无** |

B2 要求：Apply / Draft PR **独立授权**，复用 B1 的 Plan/Decision 校验能力，**不得**因「Agent 曾 ALLOW」自动放行；副作用前必须再验；不得新建绕过 B1 的平行授权。

---

## 7. 拟修改文件与库表

### 代码（优先复用，禁止无关大重构）

- `issue_fix_bot/platform/integration_manager.py` — 切断 path_plan→APPLIED；接入校验；Apply 前授权  
- `issue_fix_bot/platform/delivery_publisher.py` — artifact 门禁；dry_run≠PUBLISHED；publish 前授权  
- `issue_fix_bot/platform/quality_manager.py` — 正式 publish 拒绝 SKIPPED / 未跑 quality（按 P1）  
- `issue_fix_bot/platform/execution_policy.py`（或薄封装）— `patch_apply` / `draft_pr` 操作级 Gate  
- `issue_fix_bot/platform/http_api.py` — 错误码 / 可选 validate 动作 / 审计  
- `issue_fix_bot/platform/store.py` + `db.py` — 列扩展与状态迁移  
- `issue_fix_bot/artifact_validate.py` — 复用，必要时抽平台友好包装  
- 测试：`test_platform_integration_apply_delivery.py` + 新增 `test_b2_patch_delivery_gate.py`；**重跑 B1 回归**

### 数据库（建议小改）

`integration_patches` 增加（迁移 / `ensure_schema`）：

- `apply_mode`：`artifact` | `path_plan_preview`（preview 不得正式 APPLIED）  
- `content_sha256`  
- `validation_status`：`UNVALIDATED` | `VALIDATED` | `INVALID`  
- `base_sha`（可选）  
- `file_changes_json`（可选统计）

`delivery_records`：明确 `DRY_RUN_OK` / 保持 `DRAFT_READY` 细节位，**禁止** dry_run→`PUBLISHED`。

---

## 8. B2 实施顺序（分析结论）

1. 切断 path_plan → APPLIED（最高危）  
2. Apply 前：真实 artifact + validate + 独立 Policy  
3. Deliver/Publish：仅 `applied_from_artifact`；独立 Policy；dry_run 不作 PUBLISHED  
4. Quality：正式路径 SKIPPED≠PASSED  
5. 审计 + 幂等 + 测试 + `B2_PATCH_DELIVERY_IMPLEMENTATION.md` + commit  

已知限制（实现后仍可能保留并文档化）：无完整「授权租约」；GitHub 真实 PR 依赖凭证；workspace 为平台 integration 目录而非目标仓库生产 clone（Apply 真实性以该 workspace + `apply_patch` 为准）。
