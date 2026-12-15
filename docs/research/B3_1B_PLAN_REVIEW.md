# B3.1b 实施计划 — 独立审查报告

> 角色：Agent B（Independent QA / Architecture Reviewer）  
> 日期：2026-12-06  
> 审查基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> Worktree：`%TEMP%\b3-1b-plan-review-86164a0`（起始 porcelain 空）  
> 产品代码修改：**无** · Known Limitations 冻结版：**未改** · 真实 Docker：**未启动**  
> 审查对象：`B3_1B_IMPLEMENTATION_PLAN.md` · `B3_1B_DEPENDENCY_MAP.md` · `B3_1B_SECURITY_TEST_MATRIX.md` · 冻结版 `B3_KNOWN_LIMITATIONS.md`

---

## 总体意见

**REJECTED — 不得进入编码阶段。**

计划正确识别了 B3.1a「执行安全基础设施 ≠ 真实 Docker 执行能力」边界，模块拆分与 fail-closed / 测试分层方向合理。但对照基线源码与冻结 Limitations（尤其 **D-34 / C-26 / §16**），存在多项 **Critical** 设计缺口：把 **SQLite CAS / Permit 失效** 误当成 **Docker 进程停止与 Workspace 写能力消失**；Attempt 与生产 Queue 的实体映射仍停留在 `ensure ExecutionAttempt row`；create→bind 崩溃窗口缺少 B3.1b 内可执行的归属恢复；终态排序允许在「确认停止」前进入可交付语义的歧义；Workspace 物理路径与 Apply 互斥未做硬性决议。

这些不是「实现时再补细节」，而是编码前必须写清的安全边界。退回 Agent A 修订计划后再审。

证据类型约定：`[S]` 静态源码 · `[T]` 已有自动化测试 · `[D]` 设计推断 · `[U]` 未验证。

---

## A. ExecutionAttempt ↔ 生产 Queue

### 源码现状 `[S]`

| 实体 | 标识形态 | 创建点 |
| --- | --- | --- |
| Assignment.`dispatch_attempt_id` | `disp_{hex}` | `assignment_scheduler.dispatch_assignment` L445–456 |
| Queue `delivery_id` | **等于** `dispatch_attempt_id` | `runtime_adapter.execute_agent_instance` L349–353 |
| Platform Task / Job id | queue stamp | 同路径 L350–357 |
| `agent_executions.id` | `aex_…` | L367+ |
| `execution_attempts.id` | `att_…` | `b3/repository.py`:`create_execution_attempt` L142（`_new_id("att")`） |

**结论：** `dispatch_attempt_id` **不是** `execution_attempts.id`。生产 enqueue **从不**插入 `execution_attempts`。Dependency Map §2.1 已承认该缺口；Implementation Plan §3 仅写 `ensure ExecutionAttempt row (create if missing)`，**未**给出：

1. 唯一性约束（按 `execution_id`？按 `delivery_id`？按 generation？）  
2. Attempt 创建时机（enqueue vs Worker claim）  
3. 同一 Job 重复消费时复用 Attempt vs 升 generation  
4. 创建失败时 Job 是否仍可被执行（无归属执行权）  
5. `workspace_key` 与 `execution_workspace_path(repo, execution_id)` 的确定性公式  

### 判定

**Critical / 阻断。** 无确定数据关系不得编码 Worker 环。

### 修订要求

计划必须增加一节「实体关系与幂等」，至少包含 ER 说明与伪代码级算法：  
`Job.delivery_id` ↔ `Assignment.dispatch_attempt_id` ↔ `agent_execution_id` ↔ `execution_attempts(execution_id, attempt_generation)` UNIQUE；重复 claim / 重试规则；Attempt 创建失败 → Job fail-closed（不 start runtime、不 create 容器）。

---

## B. Docker create/start 崩溃窗口

### 源码现状 `[S]`

- `bound_container_id` 列已存在（`b3/schema.py`）。  
- **无** `bind_container` CAS 实现；**无** 确定性容器名/labels 恢复逻辑；Orphan Scanner **未编码**（Limitations §13/§56）。

### 计划评价 `[D]`

Plan §3：create → start → bind CAS。Plan §12 / Limitations I-56：孤儿推给 B3.3。  
**Docker create 与 SQLite 提交无原子事务** —— 计划未提供 B3.1b 内「create 成功、bind 前崩溃」的**确定性**处理（例如：固定 `Name=b3-{attempt_id}-g{gen}` + labels；Worker 恢复时 `containers.list(filters=labels)`；CAS 失败则 stop/remove 刚创建实例；无法归属则 fail-closed 隔离 Workspace）。

仅「bind 放在 create 后」**不能**消除窗口。

### 判定

**Critical / 阻断。** 完整 Scanner 可留 B3.3，但 **核心执行路径** 的命名/labels 恢复或等价 fail-closed **必须在 B3.1b 计划中写死并有测试**。

---

## C. Generation fencing vs 正在运行的 Docker exec（最高优先）

### 时序（对照现状 reclaim `[S]` + 计划 `[D]`）

**现状 `reclaim_attempt`（`permit.py` L260–352）：**

1. DB：Attempt → `RECLAIMING`，`tools_armed=0`，in-flight tool_ops → `FENCED_ABORTED`，Workspace 可能 `DIRTY`  
2. **然后** `interrupt.interrupt_attempt`  
3. `confirmed_stopped=False` → `STOP_FAILED` + Workspace `DIRTY`  

今日 interrupt 为 `UnimplementedContainerInterrupt`（恒不确认）`[S]`。

**计划风险：**

| 步骤 | 数据库执行权 | Docker 进程 | Workspace 写能力 |
| --- | --- | --- | --- |
| generation↑ / Permit CAS 失败 | 失效 | **可能仍在跑** | **可能仍可写 bind mount** |
| tool_op FENCED_ABORTED | 失效 | **不等价于 exec 已杀** | 同上 |
| 新 Worker 获写锁（若仅看 SQLite WRITABLE） | 新权 | 旧 exec 仍可能写 | **双写** |

冻结 Limitations **D-34 / C-26** 已写明：F39/F37 **不能**证明 Lease 过期后旧 Docker exec 停止。  
Plan §9「generation↑ → 旧 Permit/exec CAS 失败」与 Test Matrix **T-1B-14** 仅覆盖 CAS——**直接违反**该区分。

### 判定

**Critical / 阻断。** 必须规定：

1. 升 generation / 移交写权 **之前**：kill + **inspect 确认 stopped**（或等价证明无写能力）；  
2. 无法确认 → **STOP_FAILED**，Workspace 保持隔离，**禁止**新 Writer / 禁止交付；  
3. 验收：L-LIVE「旧 exec 仍运行时不得改共享 Workspace」。

`数据库执行权失效 ≠ Docker 进程停止 ≠ Workspace 写能力消失`。

---

## D. Workspace 物理路径与 Apply 互斥

### 源码现状 `[S]`

| 路径函数 | 物理目录 |
| --- | --- |
| `sandbox_manager.execution_workspace_path` | `{repo}/.issue-fix-bot/sandboxes/{execution_id}/workspace` |
| `integration_manager.integration_workspace_root` | `{repo}/.issue-fix-bot/integrations/{run_id}/workspace` |

二者 **默认不是同一目录**。SQLite `workspace_key` 互斥（`workspace_coord`）`[T]` 只在同一 key 上成立。

Dependency Map §I 提出警告，但 Implementation Plan **未做硬性决议**：  
(a) Agent Docker mount source **必须等于**某规范路径且与 Apply 协调键绑定的 path 一致；或  
(b) 明确 Apply 与 Agent **永不**共享物理树，则「同目录互斥」测试改为「禁止错误共用」+ 文档化。

### 判定

**High / 阻断编码（在共享写假设下为 Critical）。** 计划须选定 (a) 或 (b) 并给出 path 公式与测试。

---

## E. Attempt 终态与容器停止确认

### 源码 `[S]`

- Artifact Gate：仅 `status == "SUCCEEDED"` 可通过（`artifact_gate.py` L66–68）→ STOP_FAILED **不能**交付。`[T]` DEF/B3.1a  
- Plan §3：`terminal: SUCCEEDED/FAILED → interrupt → confirmed stop` —— **语序暗示先终态后停容器**，存在「先 SUCCEEDED 可被 Apply、容器仍在跑」窗口。`[D]`

### 判定

**Critical（交付安全）。** 必须改为：

`interrupt → confirmed stopped →（可选 remove）→ 才允许 mark SUCCEEDED`；  
未确认停止 → `STOP_FAILED` / FAILED，**永不** SUCCEEDED；  
remove 失败 ≠ 仍在运行：若已 confirmed stopped，可记运维事件但不伪装「清理完成」；若未 stopped，不得进入可交付态。

---

## F. Docker Security Baseline

### 源码 `[S]`

`baseline.REQUIRED_CHECKS` 已覆盖：non_root、cap_drop_all、no_new_privileges、not_privileged、no_docker_sock、read_only_rootfs、restricted_tmpfs、workspace_whitelist_mount、seccomp_not_unconfined、pinned_image_ref、network_none、no_long_lived_credentials；AppArmor/SELinux 可选。

### 计划缺口 `[D]`

审查清单中的 **CPU/Memory/PID 限制、禁止端口发布/额外 device/特权命名空间、严格 env 白名单** 未全部进入 REQUIRED_CHECKS 或 inspect 映射表。Plan §8 有部分意图，缺字段级映射与「缺失即失败」表。

### 判定

**High。** 编码前补 `inspect JSON 字段 → check` 对照表；未知/缺失 fail-closed；Mock ≠ DOCKER_PASS（矩阵分层正确，保留）。

---

## G. 宿主机文件 API 旁路

### 源码 `[S]`

- Worker：`execution_runner` → `agent_runner.run_agent`（宿主机 `Path` / subprocess / 写 artifact）。  
- Legacy：`sandbox.SafeDockerEnvironment`。  
- Plan：docker 模式改走 ToolExecutor，但 **未**穷尽 `index_run_artifacts`、collect_only、git、测试构建、mini-swe 工具面的宿主读写入口与「平台管理只读收集」生命周期。

### 判定

**High / 接近 Critical。** 须附「项目 I/O 入口清单 + 允许/拒绝」；Artifact 宿主机读取必须：只读、在写锁释放或 confirmed stop 之后、与执行锁关系写清。

---

## H. ToolExecutor 生命周期

计划提及 generation、container_id、`max_inflight_tools=1`。  
**缺口：** tool 超时后 **真正 kill exec** 与 **写锁持有至进程停止**；输出大小限制；取消 ≠ 仅标失败。  
现状 `release_permit` 在 tool_op 终态时释放 Workspace `[S]` —— 若超时先标 FAILED而容器仍写，锁会过早释放（与 C/D-34 同类）。

### 判定

**High / 与 C 联动为 Critical。**

---

## 测试矩阵独立审查

| 评价 | 说明 |
| --- | --- |
| 分层 L-LIVE/L-FC/L-MOCK/REG | **合格** |
| T-1B-01…17 覆盖面 | Baseline 属性较全；**不足** |
| **缺口** | 同 Job 重复消费幂等；create 后 bind 前崩溃恢复；**旧 Docker exec 仍运行**；Apply↔Docker **同物理目录**互斥；Tool 超时未停仍持锁；SUCCEEDED 前必须 confirmed stop；env/devices/ports/pids 等 Baseline 字段 |

不得用 T-1B-14（仅 CAS）替代旧进程隔离 live 测试。

---

## 对 Agent A 的可执行退回清单

1. 写清 Attempt↔Queue↔Execution 实体关系、唯一性、重试/重复消费算法。  
2. B3.1b 内 create/bind 窗口：确定性 Name/labels + 恢复或 fail-closed（不把核心路径甩给 B3.3 Scanner）。  
3. 重写 generation / reclaim 时序：确认停止（或 STOP_FAILED）**先于**新 Writer 与 SUCCEEDED。  
4. 决议 Workspace 物理路径与 Apply 互斥模型，并落到测试。  
5. 终态状态机：禁止未确认停止进入 SUCCEEDED。  
6. Baseline inspect 字段映射表 + 资源/端口/device。  
7. 宿主机 I/O 旁路清单与 Artifact 只读收集边界。  
8. Tool 超时/取消与写锁/exec 终止绑定；补测试矩阵行。

---

## 范围控制合规

未要求解决 B4 跨进程 claim、完整 Orphan Scanner、脏盘自动回滚、默认外网、Windows live 签收——**合格**。  
但不得用非目标回避上述 Critical 项——**当前计划存在该回避倾向（尤其孤儿与旧 exec）**。
