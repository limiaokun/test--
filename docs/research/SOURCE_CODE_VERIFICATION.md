# Issue Fix Bot — 针对性源码核验

> **日期：** 2026-12-05  
> **范围：** 沿实际调用链阅读实现；**未改代码**；**未跑有副作用的测试/脚本**。  
> **依据：** 源码与现有测试文件内容（测试结论以文件断言为准，非本次执行结果）。

---

## 问题 1：审批闸门（Plan → Policy → Decision → Orchestration → Execution）

### 完整调用链

```text
POST /api/plans
  → http_api (create plan)
  → store.create_development_plan(..., auto_policy=True)
      → policy.evaluate_plan_risk(...)
      → 写 development_plans.status / policy_decision
      → 若 REQUIRE_APPROVAL：插入 decisions(status=PENDING)

POST /api/decisions/{id}/resolve
  → store.resolve_decision(outcome=APPROVED|...)
      → decisions.status = outcome
      → development_plans.status = APPROVED|REJECTED|...

POST /api/orchestrations
  → store.create_orchestration_run(plan_id=...)
      → 要求 plan.status ∈ {READY, APPROVED}
      → 拒绝 DENY / 其它状态（含 AWAITING_APPROVAL）

POST /api/orchestrations/{id}/start
  → store.transition_orchestration_run(action=start)
      → assignments PENDING → READY
  → runtime_adapter.start_ready_assignments(...)
      → execute_agent_instance(...) 入队

并行旁路（不经 Orchestration）：
POST /api/agents/instances/{id}/execute
  → runtime_adapter.execute_agent_instance(...)
      → 不读 plan.policy_decision / decision 状态
```

### 关键代码证据

**Policy 评估** — `issue_fix_bot/platform/policy.py` · `evaluate_plan_risk`

```127:134:issue_fix_bot/platform/policy.py
    if level == "critical":
        decision = "DENY"
        ...
    elif level == "high":
        decision = "REQUIRE_APPROVAL"
        reason = "High risk: auth/security/migration-sensitive changes need human approval."
```

**创建 Plan 落库状态** — `store.create_development_plan`（约 L1405–1532）

- `REQUIRE_APPROVAL` → `status="AWAITING_APPROVAL"` + 插入 `decisions`  
- `ALLOW` → `status="READY"`（**无需 Decision**）  
- `DENY` → `status="REJECTED"`

**编排创建闸门** — `store.create_orchestration_run`

```3345:3348:issue_fix_bot/platform/store.py
        if plan.status not in {"READY", "APPROVED"}:
            raise ValueError("plan_not_executable")
        if plan.policy_decision == "DENY":
            raise ValueError("plan_denied_by_policy")
```

**Execute 无审批检查** — `runtime_adapter.execute_agent_instance`（约 L206–240）

- 检查：instance 存在、非 RUNNING/CANCELLED、`enforce_budget`  
- **不检查：** `plan.status`、`policy_decision`、Decision 是否 APPROVED

**HTTP 直接执行入口** — `http_api.py` L2086–2137：`POST .../agents/instances/{id}/execute` 直接调 `execute_agent_instance`，无 Plan/Decision 前置条件。

### 相关测试与边界

| 测试 | 覆盖 | 未覆盖 |
| --- | --- | --- |
| `tests/test_platform_orchestrations.py::test_orchestration_rejects_unapproved_high_risk` | 高风险未批 → 创建 orchestration 返回 `plan_not_executable` | 未测 execute 旁路 |
| `tests/test_platform_plans.py::test_plans_api_auto_allow_and_high_approval` | high → AWAITING_APPROVAL | — |
| `tests/test_platform_runtime_adapter.py::test_execute_instance_enqueues_task` | **无 Plan 也可 execute 入队** | 等于证明旁路存在 |

### 实际行为

1. **经 Orchestration 创建路径：** 高风险未审批 → 无法 `POST /api/orchestrations`（有效）。  
2. **ALLOW/READY（中低风险）：** 无 Decision 即可编排/执行。  
3. **审批通过后：** `resolve_decision(APPROVED)` → plan=`APPROVED` → 可创建并 start orchestration。  
4. **start 本身不再复查 Decision**（只要求已存在的 orchestration；创建时已卡过 status）。

### 绕过路径（确认存在）

| 路径 | 能否绕过高风险审批 | 证据 |
| --- | --- | --- |
| `POST /api/agents/instances/{id}/execute` | **能** | 无 plan/decision 检查；runtime adapter 测试无 plan 即可 QUEUED |
| 为高风险 Plan 手动建 Instance 再 execute | **能** | 同上；execute 不读 plan 状态 |
| CLI / GHA `prepare→agent→publish` | **能（平台外）** | 完全不经 platform policy |
| Workflow `advance` / `resume` | 不直接执行 Agent，但可**虚假推进**审批 step（见问题 5） | `workflow_manager` |

### 最终结论

**部分有效，非强制闸门。**  
Orchestration **创建**对 `AWAITING_APPROVAL` 有硬拒绝；但 **Agent Execution 主入口可完全绕过 Policy/Decision**。高风险「未审批不能跑」在产品语义上**不成立**。

---

## 问题 2：Docker 沙箱生命周期

### 完整调用链（平台 Runtime Adapter 路径）

```text
execute_agent_instance
  → allocate_sandbox_for_execution
      → prepare_execution_workspace(repo_root, execution.id)
           # .issue-fix-bot/sandboxes/{execution_id}/workspace
           # git worktree / local clone / init
      → resolve_platform_sandbox_mode()  # docker if非Windows且docker可用 else local
      → start_sandbox_lease(...)
      → create_sandbox_instance(status→READY)
      → build_execution_docker_profile(...)
           # 若 mode==docker：docker create --name ifb-{sandbox_id} ... sleep infinity
  → job.payload 写入 sandbox_id / sandbox_workspace / sandbox_mode

queue.process_one_job
  → is_local_sandbox_job(payload) == True（有 sandbox_workspace + platform source）
  → run_local_sandbox_job(...)
      → build_platform_run_context(... update={"sandbox": "local"})  # 强制 local
      → run_agent(context, workspace, artifact_dir)
           # create_environment → SafeLocalEnvironment（宿主机进程）
      → 成功：sandbox status → READY（保留）；失败：FAILED
      → **不调用** release_sandbox / docker rm

取消/回收：
  cancel_execution / reclaim_timed_out / API release
  → release_sandbox → _destroy_docker_container + destroy_execution_workspace
```

### 关键代码证据

**每 Execution 独立工作区** — `sandbox_manager.prepare_execution_workspace` / `execution_sandbox_root`（L34–40, L75–160）

**Docker create（不 start 用于跑 Agent）** — `build_execution_docker_profile`（L201–218）

```201:218:issue_fix_bot/platform/sandbox_manager.py
    # Pre-create (do not start) so each execution owns a container identity.
    ...
    cmd = [
        docker, "create", "--name", name, *profile["run_args"],
        cfg.sandbox_image, "sleep", "infinity",
    ]
```

全仓库检索：**无 `docker start` 调用**；`container_id` 仅写入 hardening，供 `_destroy_docker_container` 清理。

**执行路径强制 local** — `execution_runner.build_platform_run_context`

```87:87:issue_fix_bot/platform/execution_runner.py
    config = effective.config.model_copy(update={"sandbox": "local"})
```

**Worker 走 local sandbox job** — `queue.process_one_job` L445–451 → `run_local_sandbox_job`；成功报告 `execution_path: "local_sandbox"`（execution_runner L263）。

**Windows / 无 Docker** — `resolve_platform_sandbox_mode`：`os.name == "nt"` 或无 docker → **local**（sandbox_manager L28–31）。

**失败/取消清理**

| 场景 | 是否清理容器/工作区 |
| --- | --- |
| 执行成功结束 | **否**（sandbox 留 READY；工作区保留） |
| 执行异常 FAILED | **否**（不自动 release） |
| `cancel_execution` | **是** → `release_sandbox` |
| lease 过期 `reclaim_sandboxes` | **是** → status EXPIRED |
| 手动 `POST .../sandboxes/{id}/release` | **是** |

### 相关测试与边界

| 测试 | 覆盖 |
| --- | --- |
| `tests/test_platform_exe021_sandbox.py` | 两 Execution 不同 workspace/lease；release 后目录删除 |
| `tests/test_platform_exe023_025.py` | allocate/release；cancel 释放 sandbox |
| **无测试** | Agent 命令实际在预创建 Docker 容器内执行 |

### 实际行为

- **独立工作空间：是**（按 `execution_id` 的 worktree/目录）。  
- **独立 Docker 容器跑命令：否**（平台执行强制 local；预创建容器若存在也不承载 `run_agent`）。  
- **每次 Execution 强制 docker：否**（Windows 必 local；Linux 也仅「可选 create」，执行仍 local）。

### 绕过 / 降级路径

- BotConfig `sandbox=docker` 在 **CLI 直跑 `agent_runner`** 时可走 DockerEnvironment；**平台 adapter 路径被强制覆盖为 local**。  
- 无模型 Key 时 `_should_collect_only` → 不跑 Agent，只写 collect-only 产物（仍在 local workspace）。

### 最终结论

**独立工作区：已实现。独立容器内执行：未真正实现。**  
Lifecycle 中「create container」与「在容器内执行」断裂；成功路径默认不销毁工作区，依赖 cancel/reclaim/手动 release。

---

## 问题 3：Patch 交付（Collect → Apply → Quality → Delivery → Publish）

### 完整调用链

```text
POST /api/integrations  (+ orchestration_run_id)
  → integration_manager.create_integration_from_orchestration

POST .../collect
  → collect_patches_from_orchestration
      → 对每个 agent_execution 建 integration_patches
      → fix/ci_fix → PENDING；patch_ref=platform_task_id（未必有真实 patch 文件）
      → 非 fix 模式 → SKIPPED

POST .../apply
  → apply_integration_patches
      → _resolve_patch_file(task artifact kind=patch)
      → 有 artifact → apply_patch → notes=applied_from_artifact
      → 无 artifact → path_plan：按 affected_paths 写占位文件 + marker
           notes=path_plan_validated_no_artifact
           status 仍标 APPLIED

POST .../quality  （可选）
  → quality_manager.run_integration_quality
  → 无 test_command → SKIPPED；dry_run → PASSED

POST .../deliver
  → create_draft_delivery
      → 只要存在 status=APPLIED 的 patch 即可
      → DRAFT_READY + ready_for_draft_pr=True

POST /api/deliveries/{id}/publish
  → publish_delivery
      → dry_run=false 时 ensure_quality_for_publish（有 test_command 才强制）
      → sync 集成 workspace 文件 → clone → Draft PR
      → 不要求 notes==applied_from_artifact
```

### 关键代码证据

**无 artifact 仍 APPLIED** — `integration_manager.apply_integration_patches` L401–431

```401:431:issue_fix_bot/platform/integration_manager.py
            else:
                # Path-plan apply: materialize affected paths then commit
                for rel in paths:
                    ...
                        target.write_text(
                            f"# integrated by {patch.id}\n", encoding="utf-8"
                        )
                ...
                note = "path_plan_validated_no_artifact"
            store.update_integration_patch_status(
                ...
                status="APPLIED",
                notes=note,
            )
```

**Delivery 只看 APPLIED 数量** — `create_draft_delivery` L491–493：`if not applied: raise ValueError("no_applied_patches")` — 不区分 path_plan。

**Publish 同步 workspace 任意文件** — `delivery_publisher.sync_workspace_into_repo`；path_plan 占位文件会出现在 changed_files。

**Quality 门可空过** — `ensure_quality_for_publish`：无 `test_command` 直接 `return`；dry_run publish 跳过 quality 检查（`publish_delivery` L142–151）。

### 相关测试与边界

`tests/test_platform_integration_apply_delivery.py::test_apply_and_deliver`：

- 创建低风险 plan → orch → start → collect → apply → deliver → **dry_run publish**  
- **未写入真实 patch artifact**；断言 `DRAFT_READY` 且 publish 的 `changed_files` 含 `README.md`  
- **直接证明：无真实 Patch Artifact 仍可走到 Draft PR（dry_run）语义**

边界：正式非 dry_run 还需 GitHub token / 绑定仓；但**无「必须有 patch artifact」门禁**。

### 实际行为

无真实 Agent 产出的 `changes.patch` 时，系统用 **path_plan 占位文件** 充当「已应用补丁」，可创建 `DRAFT_READY`，并在 dry_run（及具备凭证时的正式路径）发布 Draft PR。

### 绕过路径

- 不跑 Agent / collect_only / 失败 execution 若仍有 PENDING+paths → apply 可 path_plan。  
- 跳过 quality：不配置 `test_command`，或 `publish` 使用 `dry_run: true`。

### 最终结论

**可以。** 没有真实 Patch Artifact **仍可**创建正式交付记录并进入 Publish（至少 dry_run 已被测试确认；正式 publish 同样不检查 artifact 种类）。path_plan 是**一等公民降级路径**，不是错误分支。

---

## 问题 4：多 Agent（Orchestration Start 后的执行与协作）

### 完整调用链

```text
create_orchestration_run
  → orchestrator.build_team_plan  # 角色匹配 + parallel_group
  → 为每个 member create_agent_instance + assignment(PENDING)

POST .../orchestrations/{id}/start
  → transition：PENDING → READY
  → start_ready_assignments
      → 过滤 READY、depends_on 均 SUCCEEDED、受 max_concurrency 限制
      → 对每个：execute_agent_instance → 独立 queue job + 独立 sandbox workspace

worker：每个 job 独立 run_local_sandbox_job / run_agent
  → 更新 execution/instance SUCCEEDED|FAILED
  → **不**更新 assignment → SUCCEEDED（代码断链）

结果回收：
  → 人工/API：integrations collect（按 execution 列表收集，非会话合并）
  → 无跨 Agent 共享上下文 / 协商协议
```

### 关键代码证据

**Team Plan 非运行时协作** — `orchestrator.build_team_plan`（分配 template/role/parallel_group）。

**并行 = 多个独立 Job** — `runtime_adapter.start_ready_assignments` L453–465 循环调用 `execute_agent_instance`。

**Assignment 成功态断链** — 全库仅：

- `runtime_adapter`：assignment → **RUNNING**（enqueue 时）  
- **没有任何** execution 完成后把 assignment 标为 `SUCCEEDED` 的调用  

因此 `depends_on` 等待 `dep_asg.status == "SUCCEEDED"`（L444–450）在自动路径下**无法推进后续依赖任务**（除非另有手工改库/API，当前未见）。

**无协作** — Agents 不共享 transcript；collect 只聚合各 execution 的 patch 元数据/artifact。

### 相关测试与边界

| 测试 | 覆盖 |
| --- | --- |
| `test_platform_orchestrations.py` | 创建/暂停；拒绝未审批 plan |
| `test_platform_exe021_sandbox.py` | 两 instance 各 execute → 两 sandbox |
| **无测试** | 多 assignment 依赖链自动接力；Agent 间协作协议 |

### 实际行为

- Start 时可为**无依赖**的多个 assignment 各入队一个单 Agent Job（受 concurrency）。  
- 每个 Job：独立 workspace、独立 DefaultAgent 会话。  
- **不是**多 Agent 同会话协作；结果靠事后 Integration collect 拼装。  
- 依赖图自动编排**因 assignment 成功态未回写而残缺**。

### 绕过路径

- 直接对任意 instance `execute`（无 orchestration）。  
- 手动多次 start / 手工改 assignment 状态（若有权限）——非设计协作。

### 最终结论

**当前并行任务 = 多个独立单 Agent Job。**  
存在「Team Plan + 多 Instance + 多 Execution」的数据结构，但**无运行时多 Agent 协作**；依赖调度因状态回写缺失而不完整。

---

## 问题 5：Workflow 是否驱动业务执行

### 完整调用链

```text
POST /api/workflows/from-orchestration
  → workflow_manager.create_workflow_from_orchestration
      → build_schema_from_orchestration（节点：approval? → agent* → quality → delivery → end）
      → 持久化 definition/version/run/steps（步骤状态 PENDING）

POST /api/workflows/{id}/start
  → transition_workflow_run(action=start)
      → _activate_step(第一个 PENDING)
      → approval → WAITING_APPROVAL；其它 → RUNNING
      → **不**调用 execute_agent_instance / quality / delivery

POST /api/workflows/{id}/advance
  → advance_workflow_run
      → 当前 step 标 SUCCEEDED
      → 激活下一 PENDING
      → **不**触发真实 Agent/集成/发布

POST /api/workflows/{id}/resume  （WAITING_APPROVAL）
  → 将 approval step 标 SUCCEEDED 后继续
      → **不**校验 Decision 表是否已 APPROVED
```

### 关键代码证据

**`_activate_step` 只改状态** — `workflow_manager.py` L399–417：无业务副作用。

**`advance_workflow_run`** — L333–338：直接 `status="SUCCEEDED"`，无 kind 分支去调 runtime/integration。

**测试自行循环 advance** — `tests/test_platform_workflows.py` L148–180：HTTP `advance`/`resume` 直到 `SUCCEEDED`，**全程不 enqueue Agent、不 collect/apply/publish**。

**与真实执行的关系：** Workflow schema 里的 `assignment_id` / `agent_instance_id` 仅作元数据字段；advance **从不读取并执行它们**。

真实执行仍依赖人工/其它 API：

- `/api/orchestrations/{id}/start` → agents  
- `/api/integrations/.../collect|apply|quality|deliver`  
- `/api/deliveries/.../publish`

### 相关测试与边界

| 测试 | 覆盖 | 边界 |
| --- | --- | --- |
| `test_workflow_from_orchestration_and_advance` | 状态机 start/advance/resume → SUCCEEDED | 不验证业务副作用 |
| `test_validate_workflow_schema_rejects_bad_kind` | schema 校验 | — |

### 实际行为

Workflow Engine = **可持久化的步骤状态机 + API 推进器**。  
**不驱动** Agent Execution / Quality / Delivery 的真实副作用。

### 绕过路径

- 完全不建 Workflow，直接 orch + integration API。  
- Workflow 标 RUNNING 的 agent step 与真实执行无关，可「空转」到 SUCCEEDED。  
- `resume` 可在无 Decision 批准的情况下通过 workflow 内 approval 节点。

### 最终结论

**Workflow 目前主要依赖人工（或外部调用方）多次调 API 推进状态；不真正驱动业务执行。**  
与 Orchestration/Agent/Integration 是**弱关联元数据**，非编排主控。

---

## 总表

| # | 问题 | 最终结论 | 严重程度 |
| --- | --- | --- | --- |
| 1 | 审批闸门 | Orchestration 创建有闸；**Execute API / CLI 可绕过** | 高 |
| 2 | Docker 沙箱 | **独立 workspace 有**；**容器内执行无**（平台强制 local） | 高 |
| 3 | Patch 交付 | **无真实 patch 仍可 path_plan → Draft PR** | 高 |
| 4 | 多 Agent | **多个独立单 Agent Job**；无协作；依赖回写断链 | 高（相对目标语义） |
| 5 | Workflow | **状态机 + 人工 advance**；不驱动执行 | 中高 |

---

## 对后续产品设计的直接含义（非改码建议范围外的事实）

1. 若产品要求「高风险未批不能跑」，必须在 **`execute_agent_instance`（及 CLI）** 加硬闸，而不仅卡 `create_orchestration_run`。  
2. 若产品要求「每 Execution 独立容器」，需打通 **start 容器 → 在容器内 create_environment → 结束后 destroy**；现状 create 与执行脱节。  
3. 若产品要求「无真实 diff 不能开 PR」，需在 `apply`/`create_draft_delivery`/`publish_delivery` 拒绝 `path_plan_validated_no_artifact`。  
4. Orchestrator 应文档化为 **Team Plan Scheduler**；依赖自动接力需补 assignment 终态回写 + 完成后再次 `start_ready_assignments`。  
5. Workflow 若要成为主控，advance 必须调用真实 manager；否则应标明为「可视化进度板」。

---

## 证据索引（文件）

| 主题 | 文件 |
| --- | --- |
| Policy | `issue_fix_bot/platform/policy.py` |
| Plan/Decision/Orch store | `issue_fix_bot/platform/store.py` |
| Execute / start assignments | `issue_fix_bot/platform/runtime_adapter.py` |
| HTTP 路由 | `issue_fix_bot/platform/http_api.py` |
| Sandbox | `issue_fix_bot/platform/sandbox_manager.py` |
| 平台执行 | `issue_fix_bot/platform/execution_runner.py` |
| Worker | `issue_fix_bot/queue.py` |
| Cancel/reclaim | `issue_fix_bot/platform/execution_control.py` |
| Integration/Delivery | `issue_fix_bot/platform/integration_manager.py`, `delivery_publisher.py`, `quality_manager.py` |
| Team plan | `issue_fix_bot/platform/orchestrator.py` |
| Workflow | `issue_fix_bot/platform/workflow_manager.py` |
| 测试 | `tests/test_platform_orchestrations.py`, `test_platform_runtime_adapter.py`, `test_platform_exe021_sandbox.py`, `test_platform_exe023_025.py`, `test_platform_integration_apply_delivery.py`, `test_platform_workflows.py` |
