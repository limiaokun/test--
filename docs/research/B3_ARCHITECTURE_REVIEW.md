# B3 Docker Sandbox — 架构梳理（冻结候选版）

> 基线：`0399299a149b2c083d98b8856436b559720cac6e`  
> 状态：**主体认可 · B3.0 未批准** · 本轮仅文档  
> 决策：[`B3_ARCHITECTURE_DECISIONS.md`](./B3_ARCHITECTURE_DECISIONS.md)  
> 标签约定：**设计决策** / **代码现状** / **未验证**

---

## 0. ToolExecutor 范围（设计决策 · 未验证）

Docker 模式：项目读/写、Shell、测试、构建、Git（或授权平台 Git API）**全部**经 ToolExecutor→当前 Attempt 容器。  
宿主机：LLM、Policy、DB、Queue。  
禁止：宿主机文件 API/Shell 访问项目 Workspace；无备用 Local 工具。

---

## 1. Fencing 与执行许可（SQLite）

### 1.1–1.2 Permit / Reclaim

`BEGIN IMMEDIATE` 同事务校验 `status`/`generation`/`tools_armed` 并登记 `tool_ops`；**不以** `SELECT FOR UPDATE` 为 SQLite 实现要求。Reclaim 同机制置 `RECLAIMING`+`tools_armed=0`。  
**不只靠「调用前看一眼 generation」。**

### 1.8 SQLite V1 部署边界

单库文件；不支持独立 SQLite 间分布式互斥；禁不可靠网络 FS；多节点/PG 须重验事务/锁/Lease/fencing。

---

## 2. Provision Lease 与 Docker

### 2.1–2.2 字段与 owner CAS

`provision_lease_*` / `scanner_claim_*`；续租须 owner 空|过期|本人，且 scanner_claim 空或过期。失租不得推进 Provision。

### 2.3 create/start fencing

事前持有效 lease → create/start → 事后重校验 Attempt/generation/owner/scanner_claim；失败不写有效 `container_id`、不 `tools_armed`、尝试清迟到容器；失败→STOP_FAILED；labels 扫孤儿（T-PRV-02/03）。

### 2.5 Docker start 与项目代码执行边界（设计决策 · 未验证）

顺序：`Claim → create/start → post-check → inspect → Baseline → tools_armed → 首次 ToolExecutor`。

| 规则 | 说明 |
| --- | --- |
| 启动命令 | start 阶段仅使用**平台控制的可信固定启动命令**（平台配置/白名单 argv） |
| 禁用户启动路径 | **不**执行用户项目 `ENTRYPOINT`/`CMD` 或项目启动脚本作为容器主进程 |
| Baseline 前 | **不得**执行任何用户项目代码（含隐式 hook） |
| 项目 I/O | Shell / 测试 / 构建 / 文件操作**只能**由 Baseline 通过后、`tools_armed=1` 的 **ToolExecutor** 发起 |
| 无法证明安全 | 启动配置无法证明上述边界时 → **不得** `tools_armed` |

测试：T-BASE-03（镜像启动命令试图改 Workspace → 启动阶段无用户写）；T-BASE-04（Baseline 前无项目工具执行）。

---

## 3. Outbox、Queue 与 Dispatcher

### 3.0 现状 vs 目标

file queue 进程内 delivery_id 去重 ≠ Outbox；Dispatcher fencing **≠** B4 跨进程 Queue claim；**不得**宣称跨 SQLite 与 File Queue 的原子事务。

### 3.1 Dispatcher Lease（owner + fence_token）

抢占写入递增 `fence_token`；失租退出发送循环。

### 3.1.1 enqueue 竞态窗口（设计决策 · 未验证）

**enqueue 前**检查 owner+token **不能**消除「检查成功 → 实际投递」之间的时间窗口。

| 规则 | 说明 |
| --- | --- |
| Outbox 条件写 | 标记 `sent`/失败等 **必须** `UPDATE … WHERE owner=? AND fence_token=?`（及行 id）；rowcount=0 → 放弃，**不得**覆盖新 Dispatcher 已写状态 |
| 失租旧实例 | **不得**覆盖新的 Outbox 状态 |
| 迟到 enqueue | 可能产生重复 Queue Job → `delivery_id` 幂等 + Attempt **`PENDING→CLAIMED`** 阻止第二 Runtime |
| 非宣称 | **不得**宣称 Dispatcher fencing 已提供 SQLite Outbox 与 File Queue 之间的原子事务 |

测试：T-DSP-03（A 检查成功后暂停 → B 获新 token → A 恢复 enqueue：迟到投递边界；无第二 Runtime）。

### 3.2–3.4

多 Job→canonical；`PENDING→CLAIMED` 唯一 Runtime；generation fencing ≠ 单 Job 保护。

---

## 4. Artifact、Apply 与 Workspace 写入协调

### 4.1–4.2

Artifact 三元组；Apply 有效性钩子后进 **不变的** B2 Policy/Patch。

### 4.3 双状态模型（设计决策 · 未验证）

| 字段 | 含义 |
| --- | --- |
| `apply_operation.status` | **本次** Apply 操作：`CLAIMED`/`APPLYING`/`SUCCEEDED`/`FAILED`/… |
| `workspace.status`（或等效） | Workspace 是否允许写入：`WRITABLE` / `APPLYING` / `AGENT_WRITING` / `DIRTY`（隔离）等 |

- Apply **失败**可关闭本次 `apply_operation`（终态 FAILED），但 **`workspace.status` 必须保持 `DIRTY`/隔离**。  
- **operation 终态不能自动解锁** Workspace。  
- 解除隔离：仅**明确恢复操作**并**验证** Workspace 后。  
- T-APL-02：**失败关闭 operation ≠ 释放 Workspace 写入权**。

### 4.3.1 Apply ↔ Agent ToolExecutor 写入互斥（设计决策 · 未验证）

两者共享 **同一 Workspace 级写入协调**（同 `workspace_key` 行 / 许可）：

| 场景 | 规则 |
| --- | --- |
| Apply 争抢 | 获取写入权前检查是否存在进行中的 **Agent Workspace 写**（如 `AGENT_WRITING` / 未结束的 workspace-scoped `tool_ops`）；有则 **不得**直接开始 Apply |
| Workspace=`APPLYING` | **禁止**新的 Agent 写操作（ToolExecutor 对项目树的写/改） |
| Workspace=`DIRTY`/隔离 | **禁止** Apply **与** Agent 写 |
| Apply 失败 | **不因** operation 关闭或 lease 释放而解除 dirty |
| 重新开放写入 | 仅：Apply **成功完整落地**，或**明确恢复并验证** Workspace |

测试：T-APL-08（Agent 写入中 Apply 争抢）；T-APL-09（Apply 期间 Agent 尝试写）。须验证**真实状态转换与写入结果**，不得只断言 Mock 返回值。

### 4.4–4.5

过期 ≠ 已停；V1 **仅隔离、不自动回滚**；成功完整落地才可解除可写限制（非 dirty）；失败/崩溃→dirty。

### 4.6 拒绝集

旧代、STOP_FAILED、缺三元组、`DIRTY`/`APPLYING` 冲突等 → 不得 Apply / 不得 Agent 写。

---

## 5. 安全基线与阶段顺序

Baseline 失败 → 永不 `tools_armed`。  
B3.1b：`Claim → create/start（§2.5 可信固定命令）→ post-check → inspect → Baseline → tools_armed → 首次 ToolExecutor`。

---

## 6. 分期硬约束

| 阶段 | 含义 |
| --- | --- |
| **B3.1a** | Fencing；Artifact；Apply 有效性；Workspace 双状态+与 ToolExecutor 互斥；Baseline Inspector/门禁/测试；Dispatcher token+Outbox 条件写模型。**不开放**真工具 |
| **B3.1b** | 可信 start → post-check → inspect → armed → 首工具 |
| **B3.3** | Scanner/运维/dirty 恢复；不首次接 Apply 门禁 |

---

## 7. 停止条件

最终补充四项已写入；**等待最终架构审查**；本轮无产品代码；**不启动 B3.0**。
