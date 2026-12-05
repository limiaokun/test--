# Issue Fix Bot — P1 分阶段实施计划

> 制定日期：2026-12-05  
> 性质：**计划文档 only** — 不修改产品代码；不宣称任何 P1 能力已实现。  
> 依据：[`P1_GAP_ANALYSIS.md`](./P1_GAP_ANALYSIS.md)、[`P1_E2E_TEST_PLAN.md`](./P1_E2E_TEST_PLAN.md)、[`SOURCE_CODE_VERIFICATION.md`](./SOURCE_CODE_VERIFICATION.md)、[`P0_SIGNOFF.md`](./P0_SIGNOFF.md)、[`P0_RELIABILITY_GAPS.md`](./P0_RELIABILITY_GAPS.md)

配套：

- [`P1_DEPENDENCY_GRAPH.md`](./P1_DEPENDENCY_GRAPH.md) — 依赖与并行关系  
- [`P1_ACCEPTANCE_MATRIX.md`](./P1_ACCEPTANCE_MATRIX.md) — 验收矩阵  

---

## 0. P1 目标与非目标

### 0.1 目标

真实完成：

```text
Requirement → Project Context → Development Plan → Policy
  → Orchestration → Agent Execution → Patch Artifact
  → Integration → Quality Check → Draft PR
```

每一步必须调用对应业务模块并留下 DB / 文件 / 审计证据；**禁止**仅翻转 status。

### 0.2 非目标（本 P1 不做或延后）

| 项 | 说明 |
| --- | --- |
| SSE | P0 已接受轮询；P1 不强制 |
| Validation Center 整体重写 | 只修并发幂等 + 与 Docker/进程终止对齐的取消模型 |
| 多 Agent 同会话协作协议 | 仍为多独立 Job；只修依赖调度与状态回写 |
| 无依据的平台推倒重来 | 复用现有模块 |
| 把 dry_run / path_plan / collect-only 说成已交付 | 禁止 |

### 0.3 架构约束（全批次适用）

1. 复用现有模块，禁止无依据整体重写。  
2. **Policy Engine 是最终权限控制者**；Orchestrator / Agent 不得改写策略结论。  
3. Orchestrator 只组织 Team / Assignment，不授权限。  
4. Agent Runtime 只执行，不自批。  
5. 每个 Execution 独立隔离。  
6. Integration 只认真实 Patch Artifact（正式路径）。  
7. Delivery 只接收过质量与安全门禁的结果。  
8. 关键操作写 DB + audit。  
9. **不得为过测试降低断言。**

### 0.4 推荐实施顺序（按代码依赖，非机械编号）

| 波次 | Batches | 理由 |
| --- | --- | --- |
| **Wave A** | **B1 Policy** ∥ **B2 Patch/Delivery 门禁** | 两者改动面正交；都应尽早堵住「假执行/假交付」 |
| **Wave B** | **B4 Assignment 调度** | 依赖执行完成回调；可先在现有 local 路径落地，再接 Docker |
| **Wave C** | **B3 Docker 真隔离** | 依赖 B1（入队已受策略约束）；与 B4 的终态/取消语义对齐后实施更稳 |
| **Wave D** | **B5 Workflow 职责** | 依赖 B1/B2/B4（及理想情况下 B3）提供真实业务终态 |
| **贯穿** | **B6 自动化测试** | 每波次合入对应单测/集成/E2E；全链路闸在 Wave D 后 |

**关键路径：** `B1 → B4 → B3 → B5`，同时 `B2` 与 `B1` 并行，`B6` 全程跟进。

用户给出的 Batch 编号保留为工作包 ID；**落地顺序以 Wave 为准**。

---

## Batch 1 — Policy 全入口门禁

### 目标

所有执行入口统一经 Policy Engine；未批准高风险任务**不得入队**；Policy 结论不可被 Orchestrator/Agent 篡改。

### 当前已实现

- `policy.evaluate_plan_risk`（`issue_fix_bot/platform/policy.py`）  
- Plan 创建时 `auto_policy` → `ALLOW` / `REQUIRE_APPROVAL` / `DENY` + `decisions`  
- `store.create_orchestration_run`：拒绝非 `READY|APPROVED`、拒绝 `DENY`  

### 当前缺陷

- `runtime_adapter.execute_agent_instance` **不读** plan/decision（`SOURCE_CODE_VERIFICATION` 问题 1）  
- `POST /api/agents/instances/{id}/execute`（`http_api.py`）直调 execute，无审批闸  
- CLI：`cli.py` → `run_agent` / `publish_changes` **不经** platform Policy  
- GHA：`.github/workflows/issue-fix.yml` 等走 CLI 路径，同样旁路  

### 本批次新增 / 修改

| 类型 | 内容 |
| --- | --- |
| 新增 | 统一闸门函数，例如 `policy.assert_execution_allowed(store, *, plan_id=..., instance_id=..., source=...)` |
| 修改 | `execute_agent_instance` 入队前强制调用闸门 |
| 修改 | HTTP execute 路由：失败返回 403/409 + 稳定 error code（如 `policy_denied` / `approval_required`） |
| 修改 | CLI `agent` / 相关子命令：绑定仓库若存在 platform plan/decision 则强制校验；无平台上下文时的行为需产品二选一（见「暂时不做」） |
| 审计 | 拒绝与放行均 `record_audit` |

### 涉及文件 / 模块

- `issue_fix_bot/platform/policy.py`  
- `issue_fix_bot/platform/runtime_adapter.py`  
- `issue_fix_bot/platform/http_api.py`  
- `issue_fix_bot/platform/store.py`（读 plan/decision/instance 关联）  
- `issue_fix_bot/cli.py`  
- `.github/workflows/issue-fix.yml` / `ci-fix.yml`（文档或预检步骤，视 CLI 策略）  
- 测试：`tests/test_platform_runtime_adapter.py`、`tests/test_platform_orchestrations.py`、新增 policy gate 测试  

### 接口变化

- **行为破坏性：** 未批准高风险的 execute 从「可入队」变为拒绝（预期）  
- HTTP：错误码契约需文档化  
- CLI：新增退出码 / 明确错误信息  

### 数据库

- **原则上不改表**。  
- 可选：`agent_executions` / audit 增加 `policy_decision_snapshot`（非必须，建议审计 JSON 即可）。  

### 具体开发任务

1. 梳理 instance → plan / assignment → decision 关联查询。  
2. 实现 `assert_execution_allowed`（只读 Policy/Decision，不写策略）。  
3. 接入 `execute_agent_instance` + HTTP。  
4. CLI：对「有 platform binding」路径接同一函数。  
5. 负向单测：高风险未批不得 enqueue。  
6. 正向：批准后可入队；ALLOW/READY 可入队。  

### 前置依赖

- 无（可立即开工）。  

### 暂时不做

- 强制所有历史 CLI/GHA 流量必须先建 Platform Plan（可作为 P1.1；本批至少堵住 **platform execute API** 与「已关联 plan 的 CLI」）。  
- 重写 Policy 规则引擎 DSL。  

### 单元测试

- DENY / AWAITING_APPROVAL / APPROVED / READY×ALLOW 矩阵  
- Orchestrator 调用 execute 时同样受阻（经 `start_ready_assignments`）  

### 集成测试

- HTTP execute 403/409 + 队列无新 job  
- Orch create 仍拒绝未批（回归）  

### E2E 验收（对应计划 ID）

- `P1-E2E-004b`、`P1-E2E-006` → **PASSED**  

### 回滚风险

- 中：会打断依赖「裸 execute」的脚本；需发布说明。  
- 回滚：特性开关 `ISSUE_FIX_BOT_POLICY_ENFORCE_EXECUTE=0`（若引入）仅用于紧急；默认强制开启。  

### Definition of Done

- [ ] 平台所有入队执行入口调用同一 Policy 闸门  
- [ ] 未批高风险：**零** queue job  
- [ ] Policy 模块无「由 Orchestrator/Agent 写回 decision」的 API  
- [ ] 负向测试合入 CI 且断言不降级  
- [ ] 审计可查询拒绝原因  

---

## Batch 2 — Patch Artifact 与 Delivery 门禁

### 目标

正式路径强制真实、非空、合法 diff 的 Patch；禁止 path_plan 冒充 APPLIED；Quality 失败或 SKIPPED≠通过时禁止发布；dry_run 不得当作正式交付豁免。

### 当前已实现

- collect / apply / quality / deliver / publish API 形态  
- `_resolve_patch_file` 可从 artifact 应用  
- dry_run publish 测试存在  

### 当前缺陷

- 无 artifact → `path_plan_validated_no_artifact` 仍 `APPLIED`（`integration_manager.py`）  
- `create_draft_delivery` 只统计 APPLIED  
- `publish_delivery` 不区分 artifact 来源；无 `test_command` 可空过 quality  

### 本批次新增 / 修改

| 类型 | 内容 |
| --- | --- |
| 修改 | apply：无合法 patch 文件 → `BLOCKED`/`FAILED`/`SKIPPED_NO_ARTIFACT`（**不是** APPLIED） |
| 新增 | `validate_patch_artifact(path) -> ok`：非空 + unified diff 基础校验 |
| 修改 | deliver：仅 `notes=applied_from_artifact`（或等价字段）可进正式 DRAFT |
| 修改 | publish：正式模式拒绝 path_plan；quality 非 PASSED 禁止；SKIPPED ≠ PASSED |
| 调整 | path_plan 仅允许显式 `preview=true` / 内部调试，且不得 `ready_for_draft_pr=true` |
| 测试 | 重写/修正 `test_platform_integration_apply_delivery.py` 中「无 patch 仍 deliver」的断言方向 |

### 涉及文件

- `issue_fix_bot/platform/integration_manager.py`  
- `issue_fix_bot/platform/delivery_publisher.py`  
- `issue_fix_bot/platform/quality_manager.py`  
- `issue_fix_bot/publisher.py`（CLI publish 对齐）  
- `issue_fix_bot/platform/http_api.py`（deliver/publish 错误码）  
- 表：`integration_patches.notes` / 可选新列 `apply_mode`  

### 接口变化

- apply 响应：无 artifact 时不再假装成功 APPLIED  
- deliver/publish：新错误 `patch_artifact_required` / `quality_not_passed` / `quality_skipped`  

### 数据库

- **建议小改：** `integration_patches` 增加 `apply_mode TEXT`（`artifact`|`path_plan_preview`）便于门禁与审计；或严格依赖 `notes`（技术债更高）。  
- `quality_runs`：区分 `PASSED` / `FAILED` / `SKIPPED`；publish 只认 PASSED。  

### 具体开发任务

1. 实现 patch 校验器。  
2. 切断 path_plan → APPLIED。  
3. deliver/publish 双重门禁。  
4. quality：未配置 test_command → SKIPPED，publish 正式路径拒绝（或要求显式 `allow_skip_quality` 仅限非生产，**默认拒绝**）。  
5. 更新集成测试为负向+正向（夹具内置最小合法 diff）。  

### 前置依赖

- **无硬依赖 B1**（可并行）。  
- 完整正向 E2E 需 Agent 产出 artifact（B3/现有 local agent）；本批可用**夹具 patch 文件**测门禁。  

### 暂时不做

- 自动修复「坏 diff」  
- 多 patch 冲突智能合并算法升级（保持现有 merge 策略，仅加门禁）  

### 单元 / 集成 / E2E

- UT：校验器；apply 无文件；publish 拒绝 SKIPPED  
- IT：夹具 artifact → APPLIED → deliver → dry_run publish 标注  
- E2E：`P1-E2E-008`、`008b`、`009`、`010`  

### 回滚风险

- 高：现有依赖 path_plan 的演示流会断 — **这是目标行为**。提供 preview API 迁移。  

### Definition of Done

- [ ] 无真实 patch **不可能**得到正式 `ready_for_draft_pr`  
- [ ] dry_run 不能写入「已正式发布」状态  
- [ ] Quality FAILED/SKIPPED 正式 publish 失败  
- [ ] 旧测试中「无 artifact 仍 DRAFT_READY」已改为期望失败或 preview-only  
- [ ] 审计含 apply_mode / quality 结论  

---

## Batch 3 — Docker 真正执行隔离

### 目标

取消平台路径强制 `sandbox=local`；真正 create/**start** 容器；Agent 命令在容器内执行；每 Execution 独立容器+workspace；容器不可用时**失败**而非静默降级；cancel/timeout 能杀真实进程；生命周期与证据清晰。

### 当前已实现

- 每 Execution 独立 workspace（`sandbox_manager.prepare_execution_workspace`）  
- Docker **create**（sleep infinity）与 destroy 清理钩子  
- CLI 路径下 `BotConfig.sandbox=docker` 可走 DockerEnvironment（与平台脱节）  

### 当前缺陷

- `execution_runner.build_platform_run_context` **强制** `sandbox: "local"`  
- 无 `docker start`；容器不承载 `run_agent`  
- Windows / 无 Docker → local（现为静默降级）  
- 成功路径默认不 release  
- 取消模型与 Validation 线程问题同构（`P0_RELIABILITY_GAPS`）  

### 本批次新增 / 修改

| 类型 | 内容 |
| --- | --- |
| 修改 | 删除/收敛强制 local；由策略 `require_docker` / 租户配置决定 |
| 修改 | create → **start** → 容器内 environment → run_agent |
| 修改 | Docker 不可用 → execution `FAILED`/`BLOCKED`，**禁止**静默 local（除非显式 `allow_local=true` 且审计） |
| 修改 | cancel/timeout → `docker kill` / stop + workspace 策略归档 |
| 修改 | 成功/失败终态明确 reclaim 策略（建议失败保留证据卷，成功可配置保留或清理） |
| 对齐 | Validation 非协作取消：优先复用「容器/子进程可杀」模型（可与本批或 B6 子任务同步） |

### 涉及文件

- `issue_fix_bot/platform/execution_runner.py`  
- `issue_fix_bot/platform/sandbox_manager.py`  
- `issue_fix_bot/platform/execution_control.py`  
- `issue_fix_bot/queue.py`（`run_local_sandbox_job` → 真正 docker job 分支）  
- `issue_fix_bot/agent_runner.py` / environment 工厂  
- `issue_fix_bot/config.py`、`models.py`  
- 测试：`tests/test_platform_exe021_sandbox.py`、`test_platform_exe023_025.py`  

### 接口变化

- execution/sandbox API 状态机增加明确 `mode=docker|local` 与失败原因 `docker_unavailable`  
- 配置项：`platform.sandbox.mode=require_docker|allow_local|local_only`  

### 数据库

- `sandbox_instances` / `agent_executions`：确保持久化 `container_id`、`sandbox_mode`、`workspace_path`（多数字段可能已有，缺则补列）。  

### 具体开发任务

1. 设计 Docker 执行时序图（create/start/exec/kill/rm）。  
2. 打通 queue job 在容器内跑 agent。  
3. 禁止静默降级。  
4. cancel/timeout 杀容器。  
5. Linux CI job 跑隔离测试；Windows 标 BLOCKED 不得假 PASSED。  

### 前置依赖

- **硬：B1**（避免未批任务在真容器里跑）。  
- **软：B4**（终态回写与 reclaim 时机一致）；可先做 Docker 再接 B4，但推荐 B4 回调点先存在。  

### 暂时不做

- Kubernetes / 远程 DinD  
- 嵌套安全编队（gVisor 等）——可后续  

### 单元 / 集成 / E2E

- UT：mode 解析；不可用 → 错误  
- IT：mock docker CLI 或 testcontainers  
- E2E：`P1-E2E-007`；取消/超时杀进程证据  

### 回滚风险

- 高：环境无 Docker 时平台执行会硬失败（目标）。需运维文档。  
- 回滚开关仅应急，默认 require_docker（生产）。  

### Definition of Done

- [ ] 平台执行路径有证据证明命令在容器内（容器 hostname/pid 证据文件）  
- [ ] 不可用 Docker → 失败，无静默 local  
- [ ] cancel 后容器不存在或已 killed；无「状态 CANCELLED 但容器内仍写文件」  
- [ ] 每 Execution 独立 container name/id  
- [ ] CI 在 Linux+Docker 绿；Windows 隔离用例 BLOCKED 文档化  

---

## Batch 4 — Agent Assignment 与依赖调度

### 目标

Execution 终态正确映射到 Assignment；触发依赖检查；满足则自动调度；失败走重试策略；避免重复调度与状态竞争。

### 当前已实现

- `build_team_plan` + assignments + `depends_on`  
- `start_ready_assignments`：过滤 READY、依赖 SUCCEEDED、concurrency  
- enqueue 时 assignment → **RUNNING**  

### 当前缺陷

- Execution 完成后**不**写 assignment `SUCCEEDED/FAILED/...`  
- 依赖图自动接力残缺  

### 本批次新增 / 修改

| 类型 | 内容 |
| --- | --- |
| 新增 | `complete_assignment_from_execution(execution)` 映射状态 |
| 修改 | worker / execution_runner 成功失败路径调用完成回调 |
| 修改 | 完成后 `start_ready_assignments`（或等价 scheduler tick） |
| 新增 | 重试：按模板/租户策略 FAILED → 新 attempt 或回 READY（需幂等） |
| 新增 | 调度锁 / `UPDATE ... WHERE status=?` 防双发 |

### 涉及文件

- `issue_fix_bot/platform/runtime_adapter.py`  
- `issue_fix_bot/platform/execution_runner.py`  
- `issue_fix_bot/platform/store.py`（assignment 更新）  
- `issue_fix_bot/platform/orchestrator.py`  
- `issue_fix_bot/queue.py`  
- 表：`orchestration_assignments`、`agent_executions`、`task_attempts`  

### 接口变化

- 内部回调为主；可选 `POST /api/orchestrations/{id}/tick` 用于修复/运维  
- assignment 状态枚举对外文档化：`PENDING|READY|RUNNING|SUCCEEDED|FAILED|CANCELLED|TIMEOUT`  

### 数据库

- 可能需要：`assignments.attempt`、`lease_owner`、`version`（乐观锁）  
- 或利用现有字段 + 严格状态机  

### 具体开发任务

1. 定义 execution.status → assignment.status 映射表。  
2. 在唯一完成路径写入（防漏）。  
3. 完成后调度下游。  
4. 重试与死信策略。  
5. 并发 start 幂等测试。  

### 前置依赖

- **软：B1**（调度触发的 execute 须受 Policy 约束）。  
- **不硬依赖 B3**（可先在 local 验证调度正确性）。  

### 暂时不做

- 跨 Orchestration 的全局优先级队列  
- 人工动态改 depends_on 图形编辑器  

### 单元 / 集成 / E2E

- UT：状态映射；依赖未满足不调度  
- IT：A→B 链，A 成功后 B 自动 QUEUED  
- E2E：`P1-E2E-011`；失败/取消/超时映射  

### 回滚风险

- 中：错误回写会导致卡死或重复跑 — 需状态机测试充分。  

### Definition of Done

- [ ] 任意 execution 终态后 assignment 有对应终态  
- [ ] 依赖链自动推进有集成测试  
- [ ] 无双 enqueue（并发 tick 安全）  
- [ ] 审计含调度事件  

---

## Batch 5 — Workflow 职责明确（V1：状态管理与协调）

### 目标

Workflow = 业务流程状态管理与协调；**不**重复实现 Orchestrator；**不**用 `advance` 手工把未执行步骤标成功；步骤状态来自真实 Orch/Integration/Quality/Delivery；未执行不得 SUCCEEDED；不得绕过 Policy/Decision。

### 当前已实现

- from-orchestration 建 schema / run / steps  
- start / advance / resume / pause / cancel API  
- 步骤元数据含 assignment_id 等  

### 当前缺陷

- `advance_workflow_run` 只改状态  
- `resume` 可不校验 Decision  
- 与真实执行弱关联  

### 本批次新增 / 修改

| 类型 | 内容 |
| --- | --- |
| 修改 | 禁止「空 advance」将 agent/quality/delivery 标 SUCCEEDED |
| 新增 | `sync_workflow_from_domain(run_id)`：从 assignment/integration/quality/delivery 拉真实状态 |
| 修改 | approval 步：仅当 Decision APPROVED（或显式拒绝）才可离开 WAITING |
| 修改 | 协调：对 READY 的 agent 步调用已有 `start_ready_assignments`（不复制编排逻辑） |
| 文档 | API 语义：advance 仅用于「人工确认已外部完成」的**受控**种类，或删除对业务步的 advance |

### 涉及文件

- `issue_fix_bot/platform/workflow_manager.py`  
- `issue_fix_bot/platform/http_api.py`  
- `tests/test_platform_workflows.py`（当前循环 advance 至成功 — **必须改断言**）  

### 接口变化

- `advance` 对 agent/quality/delivery：**409 step_not_driven_by_advance** 或改为 no-op 并返回需 sync  
- 新增 `POST .../workflows/{id}/sync`  

### 数据库

- `workflow_steps`：可选 `source_ref` / `last_synced_at`  
- 不新建第二套业务表  

### 具体开发任务

1. 冻结「假 advance」测试，改为期望拒绝或 sync。  
2. 实现 domain → workflow 投影。  
3. approval 绑定 Decision。  
4. 协调入口复用 Orch/Integration API。  

### 前置依赖

- **硬：B1**（approval/policy）  
- **硬：B4**（assignment 真实终态）  
- **硬：B2**（quality/delivery 真实结论）  
- **软：B3**（agent 步真实隔离证据）  

### 暂时不做

- 把 Workflow 做成全新 BPMN 引擎  
- 替换 Orchestrator  

### 单元 / 集成 / E2E

- UT：未执行不得 SUCCEEDED  
- IT：只 sync 不 advance 走完  
- E2E：`P1-E2E-012`  

### 回滚风险

- 中：依赖 advance 的客户端会破环 — 需 changelog。  

### Definition of Done

- [ ] 业务步骤 SUCCEEDED ⇒ 对应域对象终态已成功  
- [ ] resume 绕过未批 Decision → 失败  
- [ ] 旧「空转 advance」测试已纠正  
- [ ] 文档写明 V1 Workflow = 协调/投影，非第二 Orchestrator  

---

## Batch 6 — Validation Center / P1 E2E 自动化

### 目标

将 [`P1_E2E_TEST_PLAN.md`](./P1_E2E_TEST_PLAN.md) 逐步落成自动化；并纳入 P0 可靠性缺口（并发幂等、非协作强杀）回归。

### 当前已实现

- P0 Validation 单测 9 passed；顺序幂等通过  
- 探针脚本证明并发幂等与非协作取消缺口  
- P1 E2E **仅有设计，无 `tests/test_platform_p1_e2e.py`**  

### 当前缺陷

- 并发幂等无 DB 原子约束  
- 非协作取消仅改状态  
- P1 E2E 全 **NOT_RUN**  

### 本批次新增 / 修改

| 波次对齐 | 测试内容 |
| --- | --- |
| 随 B1 | Policy 全入口负向 |
| 随 B2 | Patch / Quality / Draft PR 门禁 |
| 随 B3 | Docker 隔离；取消/超时杀进程 |
| 随 B4 | Assignment 依赖调度 |
| 随 B5 | Workflow 真实状态 |
| 穿插 | Context 版本绑定；并发幂等；Agent 失败/取消/超时 |
| 收尾 | 全链路 Requirement→Draft PR（有模型/GitHub 则正式，否则分段 + NOT_RUN 标注） |

Validation 产品修复（建议挂在 B6 或与 B3 共享「可杀执行」）：

1. `find_active_run` + `BEGIN IMMEDIATE` / 唯一约束  
2. case 执行改子进程或容器，cancel 可杀  

### 涉及文件

- 新增 `tests/test_platform_p1_e2e.py`（或按 batch 拆分）  
- `tests/test_platform_validation_p0.py` 扩展并发  
- `scripts/p0_reliability_probe.py` → 正式 pytest  
- 夹具仓库 / patch 样例  

### 接口 / DB

- 测试不改变生产接口语义；Validation 幂等可能需 DB 迁移（见上）。  

### 前置依赖

- 各断言所对应 Batch 的 DoD；**禁止**先写弱断言等实现。  

### 暂时不做

- 全浏览器录像必过（可作为手工附录）  
- 无凭证时假装 GitHub publish PASSED  

### Definition of Done

- [ ] `P1_E2E_TEST_PLAN` 中承诺的用例均有自动化或显式 NOT_RUN 原因  
- [ ] CI 阻塞：Policy 旁路、假 patch 交付、空 Workflow advance  
- [ ] 并发幂等加压测试稳定 PASSED  
- [ ] 断言标准未下降（code review 检查清单）  

---

## 跨批次：Requirement / Context 串线

非独立 Batch，但 P1 目标链路需要：

| 任务 | 挂靠 | 说明 |
| --- | --- | --- |
| Requirement → Plan 关联字段可追溯 | B1/B6 | 审计与 E2E-001 |
| 高风险 Plan 强制已确认 Context | B1 或小补丁 | E2E-002 负向；若本 P1 不做须在验收矩阵标「暂时不做」并降风险说明 |

**建议：** Wave A 增加小型任务 **B1a Context 绑定门禁**（未 confirm 禁止高风险 Plan），否则 E2E-002 负向无法闭合。

---

## 风险总表

| 风险 | 影响 Batch | 缓解 |
| --- | --- | --- |
| 破坏现有 path_plan demo | B2 | preview 通道 + changelog |
| 无 Docker 环境执行失败 | B3 | require_docker 文档；CI 用 Linux |
| Assignment 双调度 | B4 | 乐观锁 / 条件更新 |
| CLI/GHA 与 Platform 双世界 | B1 | 分阶段强制；先 API 后 CLI |
| 测试降级压力 | B6 | 验收矩阵 + code owners |

---

## 计划状态声明

**截至本文编写时：P1 全部能力均为「计划中 / 未实现」。**  
P0 Validation Center 为 CONDITIONAL PASS；不代表 P1 链路已通。
