# P1 验收矩阵

> 日期：2026-12-05  
> 配合：[`P1_IMPLEMENTATION_PLAN.md`](./P1_IMPLEMENTATION_PLAN.md)、[`P1_E2E_TEST_PLAN.md`](./P1_E2E_TEST_PLAN.md)、[`P1_DEPENDENCY_GRAPH.md`](./P1_DEPENDENCY_GRAPH.md)  
> **状态均为计划态：未实现的能力不得标 PASSED。**

图例：

| 符号 | 含义 |
| --- | --- |
| NOW | 当前代码/核验下的预期（审查或实测） |
| TARGET | 对应 Batch DoD 后的目标 |
| OWNER | 主责 Batch |
| — | 不适用 |

执行结果列在真正跑测前保持 **NOT_RUN**。

---

## 1. 端到端链路验收

| ID | 场景 | NOW | TARGET | OWNER | 关键断言（不得降级） | 执行 |
| --- | --- | --- | --- | --- | --- | --- |
| P1-E2E-001 | Requirement 创建落库 | 代码有；E2E 未跑 | PASSED | B6 | DB 行可追溯到下游 | NOT_RUN |
| P1-E2E-002 | Context scan+confirm | 代码有；绑定未强制 | PASSED + 负向 | B1a/B6 | 未 confirm 高风险 Plan 被拒（若本 P1 接 B1a） | NOT_RUN |
| P1-E2E-003 | 低风险 Plan ALLOW | 测试文件有覆盖 | PASSED | B1/B6 | READY 无 PENDING decision | NOT_RUN |
| P1-E2E-004 | 高风险 REQUIRE_APPROVAL | 有 | PASSED | B1/B6 | AWAITING + decision | NOT_RUN |
| P1-E2E-004b | 未批不可建 Orch | 有（已测） | PASSED | B1 | `plan_not_executable` | NOT_RUN* |
| P1-E2E-005 | 批准后 Orch start 入队 | 部分 | PASSED | B1+B4 | job + execution 行 | NOT_RUN |
| P1-E2E-006 | Execute API 旁路 | **可绕过=产品失败** | **拒绝入队** | **B1** | 403/409；队列无 job | NOT_RUN |
| P1-E2E-007 | Docker 真隔离 | **强制 local** | 容器内执行证据 | **B3** | 无静默降级；Win 可 BLOCKED | NOT_RUN |
| P1-E2E-008 | 真实 Patch Artifact | 不保证 | 非空合法 diff | **B2**（产出靠 Exec） | `applied_from_artifact` | NOT_RUN |
| P1-E2E-008b | 无 artifact 不得 APPLIED | **path_plan 可 APPLIED** | 拒绝正式 APPLIED | **B2** | 非 APPLIED / 非 DRAFT | NOT_RUN |
| P1-E2E-009 | Quality 门 | 可空过 | FAILED/SKIPPED 禁发 | **B2** | SKIPPED≠通过 | NOT_RUN |
| P1-E2E-010 | Draft PR 门禁 | 无真实 patch 可走 | 仅真实 apply | **B2** | dry_run≠正式豁免 | NOT_RUN |
| P1-E2E-011 | Assignment 依赖调度 | **回写断链** | 自动接力 | **B4** | A 成功→B 入队 | NOT_RUN |
| P1-E2E-012 | Workflow 非空转 | **advance 假成功** | 域状态投影 | **B5** | 未执行≠SUCCEEDED | NOT_RUN |

\*004b 在既有 `test_platform_orchestrations.py` 有覆盖；纳入 P1 套件时仍须显式跑并记结果，不得「口头算过」。

---

## 2. Batch 完成定义对照

### B1 Policy

| 验收项 | NOW | TARGET | 执行 |
| --- | --- | --- | --- |
| Orch 创建闸门 | 有效 | 保持 | NOT_RUN |
| `execute_agent_instance` 闸门 | **无** | **有** | NOT_RUN |
| HTTP execute 负向 | **无** | 拒绝 | NOT_RUN |
| CLI 关联 plan 时闸门 | **无** | 有 | NOT_RUN |
| GHA 经 CLI 策略文档化/预检 | 旁路 | 对齐或标明缺口 | NOT_RUN |
| Policy 不可被 Orch/Agent 改写 | 设计上分离 | 保持 + 无写回 API | NOT_RUN |
| 审计拒绝原因 | 部分 | 完整 | NOT_RUN |

### B2 Patch / Delivery

| 验收项 | NOW | TARGET | 执行 |
| --- | --- | --- | --- |
| 强制真实 Patch | 否 | 是 | NOT_RUN |
| 合法 diff 校验 | 弱/无 | 有 | NOT_RUN |
| path_plan → 正式 APPLIED | **允许** | **禁止** | NOT_RUN |
| 正式 Draft PR 需真实 apply | 否 | 是 | NOT_RUN |
| dry_run 绕过正式门禁 | 可模糊 | 禁止 | NOT_RUN |
| Quality FAILED 禁发 | 部分 | 强制 | NOT_RUN |
| Quality SKIPPED≠通过 | **可当过** | **不可** | NOT_RUN |

### B3 Docker

| 验收项 | NOW | TARGET | 执行 |
| --- | --- | --- | --- |
| 取消强制 local | **强制 local** | 按策略 | NOT_RUN |
| create+start+容器内执行 | create 脱节 | 贯通 | NOT_RUN |
| 独立容器+workspace | workspace 有；容器执行无 | 双独立 | NOT_RUN |
| 不可用静默降级 | **会** | **禁止** | NOT_RUN |
| cancel/timeout 杀真实进程 | 线程假停 | docker kill/进程杀 | NOT_RUN |
| 生命周期/证据 | 成功常不回收 | 策略明确 | NOT_RUN |

### B4 Assignment

| 验收项 | NOW | TARGET | 执行 |
| --- | --- | --- | --- |
| Execution→Assignment 终态 | **缺 SUCCEEDED 等** | 全映射 | NOT_RUN |
| 依赖自动调度 | **残缺** | 有 | NOT_RUN |
| 失败重试策略 | 弱 | 明确 | NOT_RUN |
| 防重复调度 | 弱 | 条件更新/锁 | NOT_RUN |

### B5 Workflow

| 验收项 | NOW | TARGET | 执行 |
| --- | --- | --- | --- |
| 不重复实现 Orch | 名义协调 | 保持 | NOT_RUN |
| 禁止空 advance 成功 | **可空转** | 禁止 | NOT_RUN |
| 步骤状态来自域执行 | 否 | 是 | NOT_RUN |
| 未执行≠SUCCEEDED | 否 | 是 | NOT_RUN |
| 不绕过 Policy/Decision | resume 可绕 | 禁止 | NOT_RUN |

### B6 测试与 Validation 可靠性

| 验收项 | NOW | TARGET | 执行 |
| --- | --- | --- | --- |
| P1 E2E 自动化套件 | **不存在** | 存在且入 CI | NOT_RUN |
| Policy 负向 | 部分 Orch | 全入口 | NOT_RUN |
| 并发幂等 10 并行 | **加压 0/20** | 稳定 PASSED | NOT_RUN |
| 非协作取消无副作用 | **有副作用** | 进程/容器杀死后无写 | NOT_RUN |
| 断言不降级 | 政策 | code review 门禁 | — |

---

## 3. 入口覆盖矩阵（B1）

| 入口 | 文件/位置 | NOW Policy | TARGET | OWNER |
| --- | --- | --- | --- | --- |
| Orch create | `store.create_orchestration_run` | 有 | 保持 | B1 |
| Orch start → execute | `start_ready_assignments` → `execute_agent_instance` | execute 无闸 | 有闸 | B1 |
| HTTP instance execute | `http_api.py` | **无** | 有 | B1 |
| CLI agent | `cli.py` → `run_agent` | **无** | 关联 plan 时有 | B1 |
| GHA issue-fix | `.github/workflows/issue-fix.yml` | 经 CLI 旁路 | 随 CLI | B1 |
| Validation runner | `validation/runner.py` | N/A（自检） | 不授予业务执行权 | — |

---

## 4. 假成功反模式（零容忍）

以下任一出现则 **不得** 宣布对应 Batch / P1 通过：

1. 未批高风险仍 enqueue Agent job  
2. 无真实 patch 仍 `ready_for_draft_pr=true`  
3. Quality SKIPPED/FAILED 仍正式 publish  
4. Workflow advance 使未执行步骤 SUCCEEDED  
5. Docker 不可用却报告「已隔离执行」  
6. Assignment 显示成功但 execution 失败（或相反长期不一致）  
7. 测试删除/放宽负向断言以保 CI 绿  
8. cancel/timeout 仅改 DB，进程/容器仍继续写业务副作用却声称已停止  

---

## 5. P1 总签收门槛（建议）

**P1 PASS（建议）** 需同时：

1. B1–B5 各自 DoD 勾选完成  
2. 矩阵 §1 中 TARGET=PASSED 的项实测 PASSED（环境缺失项仅允许文档化 BLOCKED/NOT_RUN，且不得用其冒充主路径成功）  
3. B6 CI 阻塞假成功反模式  
4. 书面确认：Workflow V1 = 协调/投影，非第二编排器  

**P1 CONDITIONAL PASS** 仅当：B3 在 Windows 等环境 BLOCKED 但 Linux CI 全绿，且产品接受「生产必须 Docker」——仍须 B1/B2/B4/B5 满足。

**当前（计划日）：P1 未开始实施 → 总评 NOT_STARTED。**

---

## 6. 追溯索引

| 文档 | 用途 |
| --- | --- |
| [`SOURCE_CODE_VERIFICATION.md`](./SOURCE_CODE_VERIFICATION.md) | NOW 列证据 |
| [`P1_GAP_ANALYSIS.md`](./P1_GAP_ANALYSIS.md) | 缺口综述 |
| [`P0_RELIABILITY_GAPS.md`](./P0_RELIABILITY_GAPS.md) | 取消/幂等实测 |
| [`P0_SIGNOFF.md`](./P0_SIGNOFF.md) | P0 边界（不包含本矩阵能力） |
| [`p0_reliability_probe_results.json`](./p0_reliability_probe_results.json) | 并发/取消探针数据 |
