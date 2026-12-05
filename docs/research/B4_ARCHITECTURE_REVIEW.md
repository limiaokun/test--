# B4 Assignment 调度系统 — 架构梳理（开发前）

> 日期：2026-12-05 · Agent A（Developer）  
> 基线：B2/B2.1 归档 `c8f04a348d24c45ef02fc66238245294a0ac897c`（及后续条件表述钉扎）  
> 性质：**只读梳理** — 本文不宣称 B4 已实现；**尚未开始功能开发**。  
> 依据：`P1_IMPLEMENTATION_PLAN.md` Batch 4、源码 `orchestrator.py` / `runtime_adapter.py` / `queue.py` / B1·B2 门禁。

---

## 1. 当前任务执行链路

```text
Requirement / Development Plan
  → POST /api/orchestrations  (create_orchestration_run)
       · build_team_plan（role → template）
       · 为每个 plan_task 创建 AgentInstance + OrchestrationAssignment
  → POST /api/orchestrations/{id}/start
       · transition orch → RUNNING；assignments → READY（批量）
       · start_ready_assignments
            · 过滤 status=READY、depends_on 全 SUCCEEDED、orch max_concurrency
            · execute_agent_instance
                 · B1 assert_execution_allowed
                 · queue.enqueue（payload 含 agent_instance_id / assignment_id / plan_id）
                 · assignment → RUNNING；instance → RUNNING
  → Worker process_one_job
       · claim_next（文件队列 + 进程内锁）
       · B1 claim-time 再鉴权（platform agent payload）
       · execute_dispatch / local sandbox / validation
  → （缺口）Execution 终态 **未**回写 Assignment SUCCEEDED/FAILED
  → （可选）Integration collect/apply/deliver（B2）— 与 Assignment 调度解耦
```

结论：今天有「编排创建 + 一次性启动 READY 入队」，**没有**完整的 Assignment 生命周期闭环与持续调度 tick。

---

## 2. 当前 Agent 注册、创建与调用机制

| 层 | 实现 | 说明 |
| --- | --- | --- |
| Template 注册 | `agent_registry.BUILTIN_AGENT_TEMPLATES` + `store.ensure_builtin_agent_templates` | 版本字段含 `capabilities` / `tools`（如 `code`,`patch`,`review`） |
| Instance | `agent_instances` | `status` 默认 `CREATED`；执行时改 `RUNNING`；**无** AVAILABLE/BUSY/DISABLED/OFFLINE 语义 |
| 选择时机 | `create_orchestration_run` 时按 **role 别名** 绑死 template/instance | 非调度时刻的能力匹配 |
| 调用 | `runtime_adapter.execute_agent_instance` | CLI adapter 入队；可选 sandbox 行；**强制走 B1 Gate** |
| HTTP | `POST /api/agents/instances/{id}/execute` | 可带 `assignment_id` / `orchestration_run_id` |

能力缺口：template capabilities **存在但调度不用**；instance **无并发配额字段**；不可用/禁用状态未进入选人逻辑。

---

## 3. Queue / Worker 如何工作

| 组件 | 行为 | 与 Assignment 关系 |
| --- | --- | --- |
| `JobQueue`（file backend） | `enqueue` / `claim_next` / lease / retry backoff / dead | payload 可带 `assignment_id`，但 claim **不读** assignment 表状态 |
| `process_one_job` | validation / local sandbox / webhook dispatch | B1：platform agent job claim 后再鉴权 |
| `recover_task` / retry API | 二次入队 | B1.1：platform payload 入队前 Gate |
| 并发 | `max_inflight` + 进程内 `_lock` | **非**跨进程分布式锁（与 B2 条件同类限制） |

领取原子性：单进程文件队列 + lock 可防同进程双领；**跨进程/多机未证明**。B4 不得宣称已实现跨进程安全调度，除非引入 DB 级 claim。

---

## 4. 可复用模块

| 模块 | 复用方式 |
| --- | --- |
| `orchestration_assignments` | **扩展**为 B4 Assignment 载体（优先），避免平行第二套表导致双源 |
| `build_team_plan` / `normalize_role` | 保留 role→template 种子；其上叠加 capability matching |
| `start_ready_assignments` | 演进为 scheduler tick（依赖检查 + 并发预算 + 选人） |
| `execute_agent_instance` | 唯一正式入队路径；继续 B1 Gate |
| `execution_policy` / claim 再鉴权 | **不得削弱**；Retry/Recovery/Worker 已接线 |
| `agent_template_versions.capabilities` | 规范化能力词表后做匹配 |
| `queue` + `task_attempts` | 执行载体；Assignment ≠ Job |
| `record_audit` / `orchestration_events` | 扩展 assignment.* 审计事件 |
| B2 `delivery_policy` | Assignment 成功 **不**自动 Apply/Publish |

---

## 5. 当前缺少的 Assignment 能力（相对 B4 V1）

| 需求 | 现状 | 缺口 |
| --- | --- | --- |
| 独立 Assignment 语义字段 | 有 id/run/plan_task/agent/role/depends/status | 缺 priority、retry_count、max_retries、failure_reason、required_capabilities、started/completed、repository 绑定 |
| 生命周期 | PENDING→READY→RUNNING；orch complete 可批量 SUCCEEDED | Execution 终态**不**驱动 Assignment；无 QUEUED/RETRY_PENDING/CANCELLED 细粒度；无合法状态机 |
| Capability matching | template 有 caps；调度按 role | 无 required_capabilities；无「不可分配原因」结构化返回 |
| Agent 状态/并发 | instance RUNNING；orch `max_concurrency` | 无 Agent 级并发；无 DISABLED/OFFLINE |
| 可解释调度 | 仅 event `assignment_enqueued` / `assignment_enqueue_denied` | 无「为何选中/为何排除」决策记录 |
| 完成回调 | `execution_runner` 更新 execution/sandbox | **无** `complete_assignment_from_execution` |
| 依赖自动接力 | start 时检查 depends；完成后不 tick | 下游卡在 READY |
| 重试 | Queue job 层 attempts；非 Assignment 层 | 无 assignment max_retries / RETRY_PENDING / 再选人 |
| 跨进程 claim | 文件队列 | 限制需写入 Known Limitations |
| 与 Task 关联 | `platform_task_id` 在 execution/job | Assignment 行未直接挂 platform task_id |

---

## 6. 预计修改的文件及原因

| 文件 | 原因 |
| --- | --- |
| `platform/db.py` / `store.py` | Assignment 列扩展、条件更新、Agent 并发/状态字段 |
| `platform/orchestrator.py` | 能力匹配、确定性选人、调度解释 |
| `platform/runtime_adapter.py` | tick / complete 回调；QUEUED 语义；失败映射 |
| `platform/execution_runner.py`（及 worker 终态路径） | Execution → Assignment 终态唯一写入口 |
| `platform/assignment_scheduler.py`（**新建，建议**） | 状态机、重试、选人、不可分配原因（避免继续堆在 runtime_adapter） |
| `queue.py` | claim 时校验 assignment 状态/取消；可选 priority 排序键 |
| `platform/http_api.py` | Assignment 查询/取消/tick；错误码；不绕过 Gate |
| `platform/audit` 调用点 | assignment.created/assigned/queued/started/… |
| `tests/test_b4_*.py`（新建） | 任务书 §9 矩阵；真实 tmp DB + queue |
| `docs/research/B4_*.md` | Implementation / Test Guide / Known Limitations |

**刻意不改：** B2 Apply/Delivery 语义；B1 Gate 结论语义；Docker 生命周期（B3）。

---

## 7. B4 与 B3 Docker Sandbox 的接口边界

```text
Assignment (B4)
  → selected AgentInstance
  → ExecutionEnvironmentProvider.resolve(assignment)   # 接口占位
       · V1 默认：local / 现有 sandbox 行（非 Docker 生命周期）
       · 未来 B3：Docker container create/attach/destroy
  → execute_agent_instance / Worker
```

约束：

- B4 **不**实现容器创建/销毁/资源隔离。  
- 调度逻辑 **不得**写死 Docker API。  
- `sandbox_instances` 可继续作为执行环境记录；B3 替换 Provider 实现即可。  
- B3 完成后：Assignment 终态仍由 B4 回调驱动；Sandbox 失败映射为 Assignment FAILED/RETRY。

---

## 8. Policy 与安全（强制继承）

已存在且 B4 必须保持：

1. `execute_agent_instance` 入队前 Gate。  
2. HTTP retry / recover requeue Gate。  
3. Worker claim 再鉴权。  
4. B2.1 Project/Repository/Actor 隔离在 Apply/Publish（与 Assignment 调度正交，但 Assignment 不得串用审批上下文）。

B4 新增约束（实现时）：

- Assignment 创建 / 选人 / 入队 **都不等于**授权。  
- Scheduler 触发的 execute **必须**再走 Gate。  
- Retry/Recovery **必须**再走 Gate。  
- 拒绝时 Assignment 记 `dispatch.denied` + failure_reason，不得静默跳过无审计。

---

## 9. 建议的 V1 落地方向（尚未编码）

1. **扩展** `orchestration_assignments`（**保留**字面量 `READY` 语义，见 §14）。  
2. 新增 `complete_assignment_from_execution`（幂等，见 §13）+ 成功后 `scheduler_tick(run_id)`。  
3. Capability 词表对齐（可 alias），匹配「要求 ⊆ Agent caps」。  
4. Agent 级并发：**DB 持久化占用**（见 §12），不得只靠进程内锁。  
5. Priority：字段 + 确定性排序；**V1 不做优先级老化**，饥饿风险写入 Known Limitations（见 §14）。  
6. Assignment↔Queue 双写：幂等键 + 对账（见 §11）。  
7. Known Limitations：跨进程 Queue claim、无老化、Docker、非 B5 工作流。

---

## 10. 下一步

- 本补充设计决策写入后 **再次暂停**，等待产品/评审确认。  
- **收到开发确认前不得开始功能编码。**  
- 确认后按任务书实现并交付：  
  `B4_IMPLEMENTATION.md` / `B4_TEST_GUIDE.md` / `B4_KNOWN_LIMITATIONS.md` + 测试 + 不削弱 B1/B2 回归。

---

## 11. Assignment / Queue 双写一致性（设计决策）

Queue 与 Assignment 分属文件队列与 SQLite，**无法单事务原子提交**。V1 采用「DB 先行 + 幂等入队 + 对账修复」，不引入消息中间件。

### 11.1 推荐入队顺序（Dispatch）

1. **条件更新 Assignment**：仅当 `status IN ('READY','RETRY_PENDING')`（及依赖/并发已满足）时，原子改为 `QUEUED`，写入：  
   - `dispatch_attempt_id`（新 UUID，本轮调度尝试）  
   - `queue_job_id` / `platform_task_id`（若已有则复用）  
   - `queued_at`  
   若 `rowcount=0` → 他方已领取或状态非法，**中止**（防 tick 双发）。  
2. **占用 Agent 并发额度**（§12）：同一 DB 事务或紧随的条件 UPDATE。  
3. **B1 Policy Gate**（仍在副作用前）。  
4. **`queue.enqueue`**：`client_payload` 必须含稳定幂等键：  
   - `assignment_id`  
   - `dispatch_attempt_id`  
   - （可选）`execution_id` 预分配  
   File queue 今日按 `delivery_id` 幂等；B4 入队应传入 **`delivery_id = dispatch_attempt_id`**（或等价），使重复 enqueue 返回同一 job。  
5. 若 enqueue 成功：补写 `queue_job_id`（若步骤 1 尚未有）。  
6. Worker claim 成功后再将 Assignment `QUEUED → RUNNING`（条件更新），并审计 `assignment.started`。

### 11.2 失败场景与恢复

| 场景 | 检测 | 恢复 |
| --- | --- | --- |
| Assignment→QUEUED 成功，enqueue 失败 | Assignment `QUEUED` 且无对应 queue 文件 / `queue_job_id` 空超时 | tick/`reconcile_assignment_queue`：重试 enqueue（同 `dispatch_attempt_id`）；N 次后 `FAILED`/`RETRY_PENDING` + `failure_reason=enqueue_failed`，并 **释放并发额度** |
| enqueue 成功，Assignment 仍 READY | 队列存在 `assignment_id+dispatch_attempt_id`，DB 未 QUEUED | 对账：条件更新 READY→QUEUED 绑定该 job；若 Assignment 已 CANCELLED → 标记 job 取消/失败，不执行 |
| scheduler tick 重复 | 条件更新 READY→QUEUED 失败 | 第二 tick 无副作用；幂等 |
| Worker 异常退出 | job lease 过期；Assignment 可能停在 QUEUED/RUNNING | 现有 reclaim + B4：lease 过期且 Assignment RUNNING → `RETRY_PENDING` 或按策略 FAILED；**释放额度**；禁止在 CANCELLED/终态上重入 |
| 重复入队 | 同 `dispatch_attempt_id` | enqueue 幂等复用 job；不得生成第二执行意图 |

### 11.3 状态对账

- 运维/定时：`reconcile_orchestration_assignments(run_id|tenant)`：扫描 QUEUED/RUNNING 与 queue/execution 不一致行并修复或告警。  
- 审计：`assignment.queued` / `assignment.dispatch.denied` / `assignment.reconcile`。  
- **不宣称** Assignment 与 Queue 已跨存储原子一致；宣称「可对账、可幂等恢复」。

---

## 12. Agent 并发控制（设计决策）

### 12.1 持久化

在 `agent_instances`（或并列配额表）增加：

- `max_concurrent_assignments`（默认 1）  
- `running_assignment_count`（非负整数，**仅**经条件 SQL 变更）

占用（dispatch 成功路径，与 §11.1 同事务更佳）：

```sql
UPDATE agent_instances
SET running_assignment_count = running_assignment_count + 1, status='BUSY', updated_at=?
WHERE id=? AND tenant_id=?
  AND status NOT IN ('DISABLED','OFFLINE')
  AND running_assignment_count < max_concurrent_assignments;
```

`rowcount=0` → 不可选 / 不可入队。

释放（Assignment 进入 SUCCEEDED/FAILED/CANCELLED，或 QUEUED 入队失败回滚）：

```sql
UPDATE agent_instances
SET running_assignment_count = CASE WHEN running_assignment_count>0
     THEN running_assignment_count-1 ELSE 0 END,
    status=CASE WHEN running_assignment_count<=1 THEN 'AVAILABLE' ELSE 'BUSY' END,
    updated_at=?
WHERE id=? AND tenant_id=?;
```

释放必须与 **Assignment 终态条件更新** 绑定（见 §13），禁止裸 `count--`。

### 12.2 多 Worker 防超额

- 额度在 **SQLite 行锁/条件更新** 上扣减，不依赖 Python `threading.Lock` 作为正确性来源。  
- File Queue 的进程内锁 **仅**保护队列文件；**不能**代替 Agent 额度。  
- 多 Worker：谁先成功 `running_assignment_count+1` 谁获得名额；失败者不得 enqueue。

### 12.3 终态释放与重复回调

- 仅当 `complete_assignment_from_execution`（或等价）将 Assignment **首次**转入终态时释放一次额度。  
- Assignment 行增加 `concurrency_released INTEGER DEFAULT 0`（或 `released_at`）：释放 UPDATE 带 `AND concurrency_released=0`，成功后置 1。  
- 重复回调：终态已定且 `concurrency_released=1` → no-op。

### 12.4 Worker 异常退出

- Lease 过期 reclaim 后：若 Assignment 仍 RUNNING/QUEUED 且无活 execution → 调度器标记失败或 RETRY_PENDING，并走 **同一释放路径**（条件释放）。  
- 不得在「仅 job 文件丢失」时无限占用额度；对账任务扫描 `running_assignment_count>0` 但无非终态 Assignment 的实例。

### 12.5 明确限制

- SQLite 单写可串行化本机多进程额度；**多机多 DB 文件**不在 V1 范围。  
- 不得宣称「任意分布式部署下 Agent 并发绝对安全」。

---

## 13. Execution 终态回调幂等（设计决策）

`complete_assignment_from_execution(execution_id)` 契约：

1. 读 execution → 解析 `assignment_id`；无则 no-op。  
2. **条件更新 Assignment**：  
   - 仅当 `status IN ('RUNNING','QUEUED')`（或文档允许的集合）时写入 SUCCEEDED/FAILED/CANCELLED。  
   - 写入 `completed_at`、`failure_reason`、`completion_execution_id=execution.id`。  
   - `rowcount=0`：已终态或其他 execution 已完成 → **立即返回**（不释放额度、不 tick 下游）。  
3. 若本调用赢得终态：  
   - 额度释放（§12.3，仅一次）。  
   - 审计 `assignment.succeeded|failed`。  
   - **仅 SUCCEEDED** 时调用 `scheduler_tick` 推进依赖。  
4. 同一 execution 重复回调：因 `completion_execution_id` 已设或状态已终态 → 幂等返回。  
5. **禁止**用后到的回调覆盖已确定终态（例如先 FAILED 再被 SUCCEEDED 覆盖）。  
6. tick 内下游启动仍走 §11 条件更新，防止完成回调重入导致双 enqueue。

---

## 14. 优先级策略（设计决策）

**V1 选择：不实现优先级老化（aging）。**

- 排序键（确定性）：`(-priority, created_at, id)`（priority 高者优先；同优先级按创建时间升序）。  
- **FIFO 不是完整防饥饿机制**：持续涌入的高优先级任务可使低优先级长时间得不到调度。  
- 该风险必须写入 `B4_KNOWN_LIMITATIONS.md`，**不得**在实现文档中声称「Priority + FIFO 已解决饥饿」。  
- 若后续产品要求，再单独立项做 aging（例如 `effective_priority = priority + f(wait_time)`），不在 B4 V1 混入。

---

## 15. READY 兼容性与状态语义（设计决策）

### 15.1 旧 READY 真实语义（现状代码）

- 创建 orch 时 Assignment 插入为 **`PENDING`**（agent_instance 已绑定）。  
- `transition_orchestration_run(start)`：将 `PENDING → READY`（批量）。  
- `start_ready_assignments`：只调度 **`status == READY`** 且依赖 SUCCEEDED 的行，再 enqueue，并把 Assignment 标 **RUNNING**。  

因此遗留 **READY =「编排已启动、执行者已绑定、等待被调度入队」**，**不是**「尚未选人」。  
选人发生在 create 时（role→template），不在 READY 阶段。

### 15.2 V1 状态区分（字面量尽量兼容）

| 状态 | 含义 | 与任务书对应 |
| --- | --- | --- |
| `PENDING` | orch 未 start；或未开放调度 | ≈ 等待分配/等待编排启动 |
| `READY` | **保留字面量**；执行者已绑定，可被 tick 选中入队 | ≈ 任务书 **ASSIGNED**（文档别名，**不改库内字符串**） |
| `QUEUED` | **新增**；已幂等入队，待 Worker claim | QUEUED |
| `RUNNING` | 已 claim / 执行中 | RUNNING |
| `SUCCEEDED` / `FAILED` / `CANCELLED` | 终态 | 同名 |
| `RETRY_PENDING` | **新增**；失败后等待再次调度 | RETRY_PENDING |

**不得**把现有 `READY` 改意为「未绑定 Agent」或批量 rename 为 `ASSIGNED`（避免破坏已有行与 API 客户端）。  
对外 API/文档可注明：`READY`（legacy）≡ assigned-awaiting-queue。

### 15.3 迁移规则

- 已有 DB 行：`PENDING`/`READY`/`RUNNING`/`SUCCEEDED`/`FAILED`/`CANCELLED` **保持原义**。  
- 启动后、已 enqueue 但仍显示 RUNNING 的历史歧义：对账时若存在 pending queue job 且尚未 claim，可修正为 `QUEUED`（仅当能证明未开始执行）。  
- 新列默认值：`retry_count=0`、`concurrency_released=0`、`priority=0`。  
- orch `complete/cancel/fail` 仍可批量终态化非终态行；B4 完成后应优先信赖 execution 回调，批量 complete 视为运维兜底并打审计。

---

## 16. 设计决策小结（供确认）

| # | 决策 | V1 结论 |
| --- | --- | --- |
| 1 | Assignment/Queue 双写 | DB 先 QUEUED + `dispatch_attempt_id` 幂等入队 + reconcile；不宣称跨存储原子 |
| 2 | Agent 并发 | DB `running_assignment_count` 条件增减；释放与终态/标志位绑定 |
| 3 | 完成回调 | 条件更新终态 + 单次释放 + 单次 tick；禁止覆盖终态 |
| 4 | 优先级 | 有 priority 排序；**无 aging**；饥饿 ∈ Known Limitations |
| 5 | READY | **保留**旧义；QUEUED 新状态；ASSIGNED 仅作文档别名 |

**状态：已确认并实现 V1**（见 `B4_IMPLEMENTATION.md` / `B4_TEST_GUIDE.md` / `B4_KNOWN_LIMITATIONS.md`）。

---

## 17. 任务书截断说明

用户首轮任务书在「11. 开发交付要求 → 4. Agent 能」处截断。实现 DoD 以已给出章节 + 本文件设计决策为准；截断补全若与本文冲突，以书面确认变更后的决策为准。
