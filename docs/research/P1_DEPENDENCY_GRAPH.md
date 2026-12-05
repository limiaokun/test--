# P1 实施依赖图

> 日期：2026-12-05  
> 配合：[`P1_IMPLEMENTATION_PLAN.md`](./P1_IMPLEMENTATION_PLAN.md)  
> **仅计划；无产品代码变更。**

---

## 1. 推荐波次（落地顺序）

用户 Batch 编号是工作包 ID；**实施顺序按 Wave**，避免「先做 Docker 再堵 Policy」等错误次序。

```text
Wave A (并行):  B1 Policy 全入口门禁  ∥  B2 Patch/Delivery 门禁  [∥ 建议 B1a Context 绑定]
Wave B:         B4 Assignment 与依赖调度
Wave C:         B3 Docker 真正执行隔离
Wave D:         B5 Workflow 职责明确
贯穿:           B6 自动化测试（每波次增量合入）
```

### 为何不是 1→2→3→4→5→6？

| 判断 | 说明 |
| --- | --- |
| B2 不依赖 B3 | 门禁用**夹具 patch**即可验收；不必等 Docker |
| B4 不硬依赖 B3 | 调度正确性可先在现有 local execution 上证明 |
| B3 依赖 B1 | 真容器执行前必须堵住未批入队 |
| B5 依赖 B1+B2+B4 | Workflow 只能投影真实域状态 |
| B6 非最后才开始 | 每批 DoD 必须带测试；全链路 E2E 在 Wave D 后关门 |

---

## 2. Mermaid：Batch 依赖

```mermaid
flowchart TB
  subgraph waveA [Wave A 可并行]
    B1[B1 Policy 全入口门禁]
    B2[B2 Patch Artifact 与 Delivery 门禁]
    B1a[B1a Context 绑定建议项]
  end

  subgraph waveB [Wave B]
    B4[B4 Assignment 与依赖调度]
  end

  subgraph waveC [Wave C]
    B3[B3 Docker 真正执行隔离]
  end

  subgraph waveD [Wave D]
    B5[B5 Workflow 职责明确]
  end

  B6[B6 P1 E2E / Validation 自动化]

  B1 --> B4
  B1 --> B3
  B1a -.-> B1
  B4 --> B3
  B2 --> B5
  B4 --> B5
  B1 --> B5
  B3 -.-> B5
  B1 --> B6
  B2 --> B6
  B4 --> B6
  B3 --> B6
  B5 --> B6
```

虚线：软依赖（有则更好 / 建议项）。

---

## 3. Mermaid：业务模块与 Batch 映射

```mermaid
flowchart LR
  Req[Requirement] --> Ctx[Project Context]
  Ctx --> Plan[Development Plan]
  Plan --> Pol[Policy / Decision]
  Pol --> Orch[Orchestration]
  Orch --> Asg[Assignments]
  Asg --> Exec[Agent Execution]
  Exec --> Art[Patch Artifact]
  Art --> Int[Integration Apply]
  Int --> Qual[Quality]
  Qual --> Del[Draft PR / Publish]
  Pol -.-> Wf[Workflow 投影/协调]
  Asg -.-> Wf
  Int -.-> Wf
  Qual -.-> Wf
  Del -.-> Wf

  B1[-B1-]:::b --> Pol
  B1 --> Exec
  B2[-B2-]:::b --> Art
  B2 --> Int
  B2 --> Qual
  B2 --> Del
  B3[-B3-]:::b --> Exec
  B4[-B4-]:::b --> Asg
  B5[-B5-]:::b --> Wf
  B6[-B6-]:::b --> Req
  B6 --> Del

  classDef b fill:#f5f5f5,stroke:#333,stroke-dasharray: 4 2
```

---

## 4. 并行与互斥

| 组合 | 可否并行 | 条件 |
| --- | --- | --- |
| B1 ∥ B2 | **可以** | 改动文件集合基本正交（policy/runtime vs integration/delivery） |
| B1 ∥ B4 | 有限 | B4 合入前 B1 应已合并，否则测试会在未闸门环境绿 |
| B2 ∥ B4 | **可以** | 无直接代码冲突 |
| B3 ∥ B5 | **不建议** | B5 需要稳定执行/交付终态语义 |
| B3 ∥ B4 后半 | 谨慎 | 容器生命周期与 assignment 完成回调同一区域，易冲突；建议 B4 先合主干再开 B3 |
| B6 与任意 | **可以（增量）** | 只添加测试/夹具时冲突低；Validation schema 变更需与产品改动同 PR |

---

## 5. 关键路径（最短完成「真 E2E」）

```text
B1 → B2 → B4 → B3 → B5 → B6(全链路)
```

若人力允许 Wave A 并行，墙钟时间近似：

```text
max(B1,B2) → B4 → B3 → B5 → B6(全链路)
```

**不能**跳过 B1 做 B3 生产启用；**不能**跳过 B2 宣称 Draft PR 可信；**不能**跳过 B4 宣称多任务编排完成。

---

## 6. 与 P0 可靠性缺口的接合点

```mermaid
flowchart LR
  P0C[P0 非协作取消缺口] --> B3
  P0C --> B6
  P0I[P0 并发幂等缺口] --> B6
  P0I --> VFix[Validation 事务/唯一约束 随 B6]
  B3 --> Kill[容器/进程可杀模型]
  Kill --> VFix2[Validation runner 对齐 可选同批]
```

---

## 7. 入口覆盖（B1 范围示意）

```mermaid
flowchart TB
  HTTP[POST /api/agents/instances/id/execute] --> Gate[policy.assert_execution_allowed]
  OrchStart[start_ready_assignments] --> Exec[execute_agent_instance] --> Gate
  CLI[cli.py run_agent] --> Gate2[同闸门或显式无平台上下文策略]
  GHA[GHA issue-fix.yml] --> CLI
  Gate --> Q[Queue enqueue]
  Gate -->|deny| Audit[audit + no job]
```

平台路径：**必须**经 Gate。  
CLI/GHA：B1 至少覆盖「已绑定 platform plan」；全局强制属 B1 延后项（计划中已标暂时不做的边界）。
