# B3 Docker Sandbox — 架构梳理（最终修订版）

> 日期：2026-12-05 · Agent A（Developer）  
> 基线 Commit：`0399299a149b2c083d98b8856436b559720cac6e`  
> 状态：**架构方向认可 · 尚未批准 B3.0 编码** · 本文仅文档  
> 本次修订：Runtime/Tool Executor 边界、Execution/Attempt/Queue 状态图、generation fencing、身份可信分层、Mode 执行身份、**安全基线前移**

---

## 0. V1 执行边界（强制）

| 组件 | 运行位置 | 规则 |
| --- | --- | --- |
| Agent 主循环（`DefaultAgent` / 规划步） | **宿主机 Worker** | 不进容器 |
| LLM API 请求 | **宿主机 Worker**（LiteLLM 等） | **API Key 永不进入容器** |
| 项目工具命令（shell/编辑/测试等） | **仅**经 Tool Executor → 当前 Attempt 的 Docker Container | 禁止宿主机 Shell 直接跑项目命令（docker 模式） |
| Tool Executor | Worker 进程内适配器 | 每次 `execute` 校验 `attempt_id` + `attempt_generation`；只绑 `bound_container_id` |
| Docker Socket | — | **禁止**暴露给容器或 Agent |

### 0.1 现有 Runtime 差距（不得假设已支持）

今日 `run_agent`（`agent_runner.py`）：

- 主循环与 LitellmModel **已在宿主机**（符合 LLM 边界雏形）。  
- `create_environment` → `SafeLocalEnvironment` / `SafeDockerEnvironment`：工具命令经 `environment.execute`，**但**：
  - **无** `attempt_id` / `attempt_generation` 校验；  
  - 平台路径仍 **强制 local**，项目命令在**宿主机 cwd**执行；  
  - Docker 路径由 mini-swe `DockerEnvironment` 自管容器，**未**与平台 Attempt/fencing/claim-后 provision 对齐；  
  - **无**「禁止宿主机 Shell 跑项目命令」的平台级强制。

**B3 必需的 Runtime 改造（编码阶段，非已实现）：**

1. 引入 `ToolExecutor`（或等价包装）：唯一项目命令出口；构造时绑定 `(attempt_id, attempt_generation, container_id)`。  
2. `run_agent` / 平台 runner 在 docker 模式下注入该 Executor，**禁止**再把可写宿主机 `LocalEnvironment` 当作项目工具后端。  
3. 每次工具调用：DB/内存 fence 校验 → `docker exec` 仅针对 `bound_container_id`。  
4. LLM 客户端保持宿主机；容器 env 剥离密钥。  
5. 安全基线 inspect **通过后**才允许第一次工具命令（§6）。

---

## 1. 目标时序：Claim 后 Provision

```text
Enqueue Gate → Execution + Attempt(PENDING, generation=N)
→ enqueue（无容器；payload 含 execution_id/attempt_id/generation）
→ claim → Claim Gate
→ Attempt CLAIMED
→ resolve mode（持久化 §5）→ 安全基线就绪检查
→ provision（create+start）→ bind ToolExecutor
→ 身份证据（§4）→ Agent 主循环（宿主机）+ 工具进容器
→ 终态提交（带 generation）→ B4 complete → teardown
```

---

## 2. Execution / Attempt / Queue 状态映射

### 2.1 建议状态

**Execution：** `QUEUED | RUNNING | SUCCEEDED | FAILED | CANCELLED | TIMED_OUT | STOP_FAILED`

**Attempt：** `PENDING | CLAIMED | PROVISIONING | RUNNING | SUCCEEDED | FAILED | CANCELLED | TIMED_OUT | STOP_FAILED`

**Queue Job：** 现有 `pending | running | succeeded | failed | dead` …

**Assignment（B4，不改字面量）：** 经 execution 终态回调。

### 2.2 转换表

| # | 触发 | DB 更新 | Queue | 容器 | 恢复 |
| --- | --- | --- | --- | --- | --- |
| E1 | Enqueue Gate ALLOW | Execution QUEUED；Attempt PENDING；`attempt_generation=N`（Execution 内单调 +1） | enqueue | 无 | — |
| E2 | Enqueue Gate DENY | 不建或立即 FAILED | 不入队 | 无 | — |
| E3 | DB 成功、enqueue 失败 | Attempt/Execution FAILED `enqueue_failed` | 无 job | 无 | 无孤儿容器；可对账删脏 attempt |
| E4 | enqueue 成功、DB 未提交（罕见） | 重启对账：有 job 无 row → 标 dead 或补行 | 可能孤儿 job | 无 | Job 扫描 + delivery/idempotency 键 |
| C1 | claim 成功 | Job running；Attempt CLAIMED | lease | 无 | — |
| C2 | Claim Gate DENY | Attempt/Execution CANCELLED/FAILED；Assignment 可选 | job failed/dead | 无 | **无容器** |
| C3 | claim 失败（无 job） | 不变 | pending | 无 | — |
| P1 | provision 开始 | Attempt PROVISIONING | — | create | 幂等键 generation |
| P2 | provision OK | Attempt RUNNING；写 container_id；resolved_* | — | start | — |
| P3 | provision FAIL | Attempt/Execution FAILED | job failed | rm 半成品 | teardown 幂等 |
| A1 | Agent/工具成功 | Attempt+Execution SUCCEEDED | succeeded | teardown 策略 | generation 条件更新 |
| A2 | Agent/工具失败 | FAILED | failed | teardown | 同上 |
| L1 | Lease reclaim | 见 §3 七步 | dead/failed | kill+rm | fencing 失效旧回调 |
| S1 | Kill 失败 | Attempt+Execution **STOP_FAILED** | dead | 残留 | **禁止**交付 Artifact；禁同 workspace 新写入 |
| B4 | Execution 终态 | `complete_assignment_from_execution` | — | — | 幂等 |

### 2.3 DB↔Queue 非原子与孤儿

| 孤儿 | 检测 | 处理 |
| --- | --- | --- |
| Attempt QUEUED/PENDING 无 job | 超时扫描 | FAILED 或补 enqueue（同 idempotency） |
| Job 存在无 Attempt | 扫描 payload | job → dead；审计 |
| Attempt RUNNING 无容器 | inspect | FAILED + teardown_confirmed 或 STOP_FAILED |
| 容器有 ifb label 无 Attempt | orphan 扫描 | kill+rm |

---

## 3. Fencing：`attempt_generation` + Lease Reclaim

- **Fencing token = Execution 内单调递增的 `attempt_generation`（整数）**，创建 Attempt 时分配；payload/工具调用/终态提交必须携带。  
- 条件更新：`WHERE attempt_id=? AND attempt_generation=? AND status IN (...)`。

### 3.1 Reclaim 固定顺序

1. DB 条件更新：抬升/作废旧 generation（或标记 `RECLAIMING` 且 generation 失效），使旧 Worker **不能**续租、提交终态、写 Artifact。  
2. 拒绝旧回调（rowcount=0）。  
3. `docker kill` + `docker rm`（对记录的 container_id/name）。  
4. `docker inspect`：**确认不存在**（或明确已移除）。  
5. `teardown_confirmed=1`。  
6. Execution → TIMED_OUT（或策略失败态）；B4 Assignment 回写。  
7. Queue Job → dead/failed，清 lease。

**Kill 失败：** Attempt/Execution → **STOP_FAILED**；**禁止**旧 Attempt 交付 Artifact；**禁止**新 Attempt 写入同一 workspace，直至强制清理成功。

---

## 4. 容器身份验证（可信分层）

| 来源 | 可信度 | 用途 |
| --- | --- | --- |
| Docker Engine `inspect`（Id、Running、Image、Mounts、SecurityOpts、HostConfig） | **高（权威）** | 证明容器存在与配置 |
| DB Attempt 记录（container_id、generation、resolved_mode） | **高（控制面）** | 与 inspect Id 对齐 |
| Tool Executor `bound_container_id` | **高（执行绑）** | 每次 exec 前必须 == DB == inspect |
| 容器内身份文件 | **低（辅助）** | 排障/关联；**不得**单独作为「独立可信证明」 |

**禁止：** 把容器进程自己写入的 Container ID 当作唯一或高于 Engine inspect 的证据。

验收：三者一致（inspect Id、DB、bound）+ 辅助文件可选匹配 generation。

---

## 5. Sandbox Mode 执行身份（每 Attempt 持久化）

字段（设计）：

- `resolved_sandbox_mode`：`require_docker | allow_local | local_only` 解析结果意图  
- `resolved_environment_kind`：`docker | local`  
- `fallback_reason`：仅 `allow_local` 合法降级时非空  
- `fallback_audit_id`：对应审计行  

规则：

- **同一 Attempt 禁止** Docker↔Local 中途切换。  
- 需切换环境 = **新 Attempt**（新 generation）。  
- 平台 mode **优先于** Agent/BotConfig；Agent 不能改平台 mode。

---

## 6. 安全基线前移（不可延后到「纯 B3.2 才做完再跑真命令」）

**真实 Agent 项目工具命令执行前**，必须已满足最小安全基线（inspect 断言）：

- 非 root（按 `sandbox_user` 规则）  
- `cap-drop ALL`、`no-new-privileges`  
- 非 `privileged`；无 docker.sock 挂载  
- 只读根 + 受限 tmpfs（配置要求时）  
- Workspace 白名单挂载  
- Seccomp 非 unconfined（基线）；AppArmor/SELinux 支持则启用  
- 固定镜像引用（生产建议 digest）  
- 无平台长期凭据 env  

**分期含义修订：** B3.1 若合入「真工具进容器」，必须**同时**带上上述门禁；B3.2 可扩展审计/digest 策略与降级穷尽列表，但**不能**出现「先跑真命令、后补安全」的窗口。

---

## 7. Provider / 资源 / Windows

（保留前版要点）Claim 后 provision；每 Attempt 一容器；独立 workspace；Windows 真隔离以 Linux CI 为准；LLM 默认宿主机 + `network=none` 容器。

---

## 8. 下一步

审查本最终修订 + Implementation / Test / Limitations。  
**批准前禁止 B3.0 编码。**
