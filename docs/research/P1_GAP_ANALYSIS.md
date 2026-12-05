# P1 端到端链路缺口分析（只读）

> 日期：2026-12-05  
> 范围：Requirement → Draft PR 业务链路的**代码审查**  
> **未实现 P1 功能；未改产品代码。**  
> 主证据：[`SOURCE_CODE_VERIFICATION.md`](./SOURCE_CODE_VERIFICATION.md)、相关 `tests/test_platform_*.py` 文件内容与既有结论。

---

## 0. 总览

目标链路：

```text
Requirement → Project Context → Development Plan → Policy
  → Orchestration → Agent Execution → Patch Artifact
  → Integration → Quality Check → Draft PR
```

| 环节 | 模块是否存在 | 是否真实驱动业务 | P1 风险 |
| --- | --- | --- | --- |
| Requirement | 有 | CRUD/API 真实写库 | 低（需 E2E 串起来） |
| Project Context | 有 | scan/confirm 写版本 | 中（与 Plan 绑定需验） |
| Development Plan | 有 | 创建 + auto_policy | 中 |
| Policy / Decision | 有 | Orch 创建有闸；**Execute 可绕过** | **高** |
| Orchestration | 有 | Team Plan + start 入队 | 高（assignment 回写断链） |
| Agent Execution | 有 | 入队 + local 执行 | **高**（非真隔离容器） |
| Patch Artifact | 部分 | 可无真实 patch | **高** |
| Integration apply | 有 | path_plan 可 APPLIED | **高** |
| Quality | 有 | 可 SKIPPED / 空过 | 高 |
| Draft PR / Publish | 有 | 不强制真实 artifact | **高** |
| Workflow | 有 | **状态机，不驱动执行** | **高**（若当作主控） |

---

## 1. 分步证据

### 1.1 Requirement

- **路径：** `store` / `http_api` requirements CRUD；表 `requirements`（`db.py`）。  
- **状态：** 已实现 API 与落库。  
- **缺口：** 本阶段**未**跑「创建需求 → 下游全自动」E2E（**NOT_RUN**）。  
- **P1：** 证明 requirement_id 出现在 plan/context 关联字段或审计中。

### 1.2 Project Context

- **路径：** `project_contexts` / `context_versions`；`scan_local_tree` 等（`http_api` context 路由）。  
- **状态：** 扫描与版本确认有实现。  
- **缺口：** 与高风险 Policy 输入（affected paths）是否强制来自已确认 Context — 需 E2E 验证，当前审查**未**证明强制绑定。

### 1.3 Development Plan + Policy

- **路径：** `store.create_development_plan` + `policy.evaluate_plan_risk`（`policy.py`）。  
- **已验证（既有测试文件）：** high → `AWAITING_APPROVAL`；orch 创建拒绝未批（`test_platform_orchestrations.py`）。  
- **确认缺口：** `POST /api/agents/instances/{id}/execute` → `runtime_adapter.execute_agent_instance` **不读** plan/decision（`SOURCE_CODE_VERIFICATION` 问题 1）。  
- **结论：** 「高风险无法绕过 Policy」**不成立**（对 Execute 旁路）。

### 1.4 Orchestration → Agent

- **路径：** `orchestrator.build_team_plan`；`start_ready_assignments` → `execute_agent_instance`。  
- **已实现：** 多 instance 入队、独立 workspace。  
- **确认缺口：**  
  - assignment 仅见到 **RUNNING** 回写；**无** execution 完成后 → `SUCCEEDED`（全库检索结论，见核验文档问题 4）。  
  - 因此 `depends_on` 等待 `SUCCEEDED` 的自动接力**残缺**。  
- **隔离：** `execution_runner.build_platform_run_context` **强制** `sandbox: local`；Docker create 与执行脱节；Windows 必 local（核验问题 2）。

### 1.5 Patch → Integration → Quality → Draft PR

- **路径：** `integration_manager.collect/apply`；`quality_manager`；`delivery_publisher.publish_delivery`。  
- **确认缺口：** 无 artifact 时 `path_plan_validated_no_artifact` 仍 `APPLIED`；`create_draft_delivery` 只数 APPLIED；publish **不**要求 `applied_from_artifact`（核验问题 3）。  
- **既有测试含义：** `test_platform_integration_apply_delivery.py` 在无真实 patch 下仍可 dry_run 到 Draft 语义 — **证明缺口存在**，不是推测。

### 1.6 Workflow

- **路径：** `workflow_manager.advance_workflow_run` / `_activate_step`。  
- **确认缺口：** advance **只改步骤状态**，不调用 Agent/Integration/Publish；`resume` 可不校验 Decision 表（核验问题 5）。  
- **结论：** Workflow ≠ 业务主控。

---

## 2. 特别检查题（直接回答）

| 问题 | 答案 | 依据 |
| --- | --- | --- |
| Agent 是否在真正隔离执行环境运行？ | **否**（平台路径强制 local；容器不承载 run_agent） | `execution_runner.py`；`sandbox_manager.py` |
| 高风险任务是否无法绕过 Policy？ | **否**（Execute API / CLI 可绕过） | `runtime_adapter.py`；`http_api` execute |
| 是否产生真实 Patch Artifact？ | **不保证**；可走 path_plan | `integration_manager.apply_integration_patches` |
| 无真实 Patch 是否禁止正式 Draft PR？ | **否** | `create_draft_delivery` / `publish_delivery` |
| Workflow 是否真正驱动业务？ | **否** | `workflow_manager.advance_workflow_run` |
| Agent 完成后 Assignment 是否更新并自动调度依赖？ | **否**（成功态回写缺失） | 核验问题 4 |

---

## 3. 分类清单（供 P1 计划引用）

### 3.1 已有代码实现且有一定测试覆盖（仍需 E2E 串测）

- Requirement / Context / Plan CRUD  
- Policy 评估 + Orch 创建闸门  
- Orchestration start → 入队  
- Integration collect/apply/deliver API 形态  
- Workflow 状态机 API  

### 3.2 已有代码但行为与产品目标冲突（P1 必须改或改目标）

1. Execute 旁路 Policy  
2. 平台执行强制 local（假 Docker 生命周期）  
3. path_plan → Draft PR  
4. Assignment 终态不回写 → 依赖不调度  
5. Workflow advance 无业务副作用  

### 3.3 本阶段 NOT_RUN

- 真实模型 Key 下的完整 Agent 修复  
- 非 dry_run 的 GitHub Draft PR  
- Linux + 真 Docker 内执行 Agent  
- 登录后浏览器黑盒全链路  

---

## 4. 与 P0 可靠性缺口的关系

Validation Center 的线程取消/并发幂等缺口见 [`P0_RELIABILITY_GAPS.md`](./P0_RELIABILITY_GAPS.md)。  
P1 Agent 执行若继续「进程内线程 + 改状态」，会**放大**同类风险；P1 隔离方案应优先 **子进程/容器可杀**。

---

## 5. 建议的 P1 实现优先级（仅建议，未开工）

1. Execute / CLI 硬闸对齐 Policy（堵住旁路）  
2. Assignment 终态回写 + 完成后再次 `start_ready_assignments`  
3. 拒绝 path_plan 进入正式 Draft PR（或降级为明确「非补丁预览」）  
4. 平台执行真正进入容器（或文档降级为 local-only）  
5. Workflow 要么驱动真实 API，要么标注为进度板  
6. Validation 并发幂等 + 非协作强杀（与 P0 附带缺口合并）
