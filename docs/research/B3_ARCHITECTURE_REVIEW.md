# B3 Docker Sandbox — 架构梳理（开发前 · 审查修订版）

> 日期：2026-12-05 · Agent A（Developer）  
> 基线 Commit：`0399299a149b2c083d98b8856436b559720cac6e`  
> 修订：按架构审查意见更新（Provision 时机、Attempt、Lease/Fencing、安全基线、Mode 优先级、身份证据、故障恢复）  
> 性质：**只读文档** — **尚未批准编码**；禁止宣称 B3 已实现。

---

## 1. 现状链路（平台路径 · 问题陈述）

```text
今日（有缺陷）：
  Gate → allocate_sandbox（可能 docker create 未 start）→ enqueue
  → Worker claim + Gate → 强制 local run_agent
```

问题：入队前 provision 易在「Decision 撤销 / enqueue 失败 / 无人 claim」时遗留容器或半成品资源；平台又强制 local，容器形同虚设。

---

## 2. 目标时序：Worker Claim 后 Provision（首选）

**决策：Docker 容器的 create/start 发生在 Worker 成功 Claim 且 Claim-time B1 Gate ALLOW 之后。**

```text
1. B1 enqueue-time Gate ALLOW
2. 创建 AgentExecution（QUEUED）+ Attempt 记录（attempt_no=N, status=PENDING）
3. 准备 Attempt Workspace 路径约定（可 mkdir 元数据，不 start 容器）
4. queue.enqueue（payload: execution_id, attempt_id, attempt_no, fencing_token, …）
   · 此阶段 **不** docker create/start
5. Worker claim_next
6. B1 claim-time Gate（撤销 Decision → 拒绝；job failed/dead；**无容器可泄漏**）
7. B4 Assignment QUEUED→RUNNING（若有）
8. provider.provision(execution, attempt)：
     · 校验 fencing_token / attempt 仍为当前代
     · workspace 就绪（见 §4）
     · docker create + start（name 含 execution_id + attempt_id）
     · 写入 sandbox_instances + attempt.container_id
9. 绑定 Environment → 仅对该 container_id 执行
10. 收集身份证据（§8）→ Agent 运行 → 终态
11. B4 complete_assignment_from_execution（若有）
12. provider.teardown(attempt)（幂等）
```

### 2.1 异常矩阵（Provision 时机下）

| 异常 | 期望 | 资源 |
| --- | --- | --- |
| Provision 成功但…（本模型下 enqueue 已在前） | N/A 于「先 provision」路径 | — |
| **enqueue 失败**（DB/队列） | execution/attempt FAILED；无容器 | **无泄漏** |
| **Decision 撤销 → claim Gate 拒绝** | job failed；execution CANCELLED/FAILED | **无容器** |
| **Queue job 取消 / dead** | 若尚未 provision：只改 DB；若已 provision：teardown | kill+rm |
| **Worker claim 失败**（锁/空闲） | job 仍 pending；无容器 | **无泄漏** |
| **create 成功 start 失败** | attempt FAILED `docker_start_failed`；rm 已 create 容器 | 幂等 teardown |
| **Worker 崩溃**（执行中） | lease 过期 → reclaim：kill 容器 + TIMED_OUT；fencing 使迟到回调失效 | 见 §5 |
| **入队前 Gate 拒绝** | 不建 attempt 容器；不 enqueue | **无泄漏** |

若实现阶段因遗留代码暂时保留「入队前 allocate workspace」，仍 **禁止**入队前 `docker start`；任何入队前 `docker create` 必须带 TTL 标签并由 orphan 扫描回收（等效回收，次优）。

---

## 3. `ExecutionEnvironmentProvider`

| 项 | 设计 |
| --- | --- |
| 现状 | B4 占位；`resolve` 未接线 |
| B3 原则 | 调度不写 Docker API；Worker/control 只调 Provider |

```text
ExecutionEnvironmentProvider
  resolve_mode(...)          # 平台 mode 优先（§7）
  prepare_attempt_workspace(execution, attempt)   # FS 就绪，无容器
  provision(execution, attempt, fencing_token)    # claim 后 create/start
  bind_executor(attempt) → env 仅绑定 attempt.container_id
  teardown(attempt, reason)  # 幂等 kill/rm
  verify_identity(attempt) → 证据包（§8）
```

Local Provider：跳过 Docker；仍受 mode=`local_only`/`allow_local` 约束。

---

## 4. Execution × Attempt 模型

| 概念 | 定义 |
| --- | --- |
| **Execution** | 一次平台执行意图（`aex_*`）；可有多次 Attempt |
| **Attempt** | 一次可杀执行单元；**1 Attempt : 1 Container**（docker 模式） |
| **重试** | 新 `attempt_no`、新 `attempt_id`、新 `fencing_token`、**新容器**；不复用旧容器 |

### 4.1 命名与持久化

- 容器名：`ifb-{execution_id}-{attempt_id}`（或截断规则保证 Docker name 合法且唯一）。  
- DB（设计）：`agent_execution_attempts` 或等价字段：`attempt_no`、`fencing_token`、`container_id`、`container_name`、`status`、`workspace_path`、`leased_until`。  
- `sandbox_instances` 绑定 **attempt**（非仅 execution）。

### 4.2 Workspace 策略

| 策略 | 规则 |
| --- | --- |
| 目录 | 推荐 `.../sandboxes/{execution_id}/attempts/{attempt_id}/workspace` |
| 复用 | **禁止**两 Attempt 并行写同一 workspace |
| 交接 | 仅当旧 Attempt 状态 ∈ 终态 **且** `teardown_confirmed`（容器已 gone 或 fencing 失效）后，才允许新 Attempt 使用「基于旧树的 clone/reset」 |
| 默认 | 新 Attempt **独立目录**（最安全）；可选「从成功基线 copy」须在旧 Attempt fence 失效后 |

---

## 5. Lease、Kill 失败与 Fencing

### 5.1 Lease 到期顺序

```text
1. 标记 attempt reclaiming（条件更新：仍持有 fencing_token）
2. docker kill → docker rm（记录结果）
3. 若 kill/rm 失败：attempt.status=STOP_FAILED；禁止新 Attempt 写同一 workspace
4. 若成功：teardown_confirmed=1；execution TIMED_OUT；B4 complete（若适用）
5. 释放 queue lease / 标 job
```

### 5.2 Fencing Token（Attempt Generation）

- 每次创建 Attempt 生成单调 `fencing_token`（UUID 或 execution 内递增 generation）。  
- Worker 写终态 / 写 workspace / complete 回调必须携带 token。  
- DB 条件更新：`WHERE attempt_id=? AND fencing_token=? AND status IN (running…)`。  
- **旧 Worker 回调**：rowcount=0 → 忽略；不得覆盖新 Attempt 结果。

### 5.3 Kill 失败

- 不得启动新的写入 Attempt 针对同一 workspace。  
- 触发 orphan/强制回收任务；告警 `docker_kill_failed`。  
- 可选：重试 kill；仍失败则隔离目录（rename 隔离）防误写。

---

## 6. Docker 安全基线（硬要求）

| 控制 | 要求 |
| --- | --- |
| 用户 | **默认非 root**（见 `sandbox_user`） |
| Capabilities | `--cap-drop ALL`；禁止再加危险 cap |
| Privileges | `no-new-privileges`；**禁止** `--privileged` |
| Seccomp | 使用 Docker/默认或加固 profile；禁止 `seccomp=unconfined` |
| AppArmor/SELinux | **支持时启用**（Linux）；不可用记 Known Limitation，不得假装已启用 |
| Root FS | 只读 + 受限 tmpfs（`/tmp`、`/var/tmp`；noexec/nosuid；有 size） |
| 挂载 | **仅** Attempt workspace 白名单（+ 只读工具二进制如 uv）；禁止 secrets、其它租户、docker.sock |
| Socket | **禁止** `/var/run/docker.sock` |
| 镜像 | 固定 tag；**生产建议 digest**（`image@sha256:…`） |
| 凭据 | **禁止**注入平台长期 OAuth/GitHub PAT/云密钥；模型调用走宿主机/旁路策略见 §9.7 |
| 自提权 | Agent **不得**修改平台 sandbox mode 或要求 privileged |

### 6.1 `sandbox_user` 合法取值

| 值 | 含义 | 限制 |
| --- | --- | --- |
| `host` | POSIX：当前 uid:gid；Windows Desktop：映射为 `65534:65534`（nobody） | 不得解析为 0:0 |
| 显式 `uid:gid` | 必须非 root（uid≠0），除非平台管理员显式 `allow_root_user`（默认关，审计） | 禁止 Agent 传入抬权 |
| `none` / `default` / `image` | 使用镜像 USER | 若镜像 USER 为 root → **拒绝启动**（require 非 root）除非 `allow_root_user` |
| 其它非法 | 拒绝 provision | — |

平台配置覆盖 Agent/BotConfig 中不安全的 user 请求。

---

## 7. Sandbox Mode 配置优先级

```text
platform.sandbox.mode ∈ { require_docker, allow_local, local_only }
```

**优先级：** 平台配置（fleet/env/租户策略）**>** Agent / job payload / `BotConfig.sandbox`。

| Mode | 行为 |
| --- | --- |
| `require_docker` | 必须 Docker；Engine/镜像/安全参数失败 → FAILED/BLOCKED；**永不** local |
| `local_only` | 永不调 Docker；仅宿主机 LocalEnvironment |
| `allow_local` | **仅**下列情况可降级，且必须 `record_audit`： |

`allow_local` **允许降级范围（穷尽）**：

1. Docker Engine 不可用（`docker info` 失败）。  
2. 平台明确标记的开发/测试租户策略。  

**不得**因下列原因降级 local：

- 安全配置错误 / seccomp 拒绝 / 非 root 校验失败  
- 容器 create/start 失败（镜像缺失、OOM、name 冲突等）  
- Agent 请求「改成 local」  
- 任意未列异常的 catch-all  

Agent **不得**自行修改平台 Sandbox Mode。

---

## 8. 容器身份验证证据（完整包）

不得仅凭 hostname。证据文件（例 `sandbox-identity.json`）+ DB 必须对齐：

| 字段 | 来源 |
| --- | --- |
| `execution_id` | DB |
| `attempt_id` / `attempt_no` | DB |
| `fencing_token` | DB |
| `container_id` | `docker create` 返回 / inspect |
| `container_name` | 约定名 |
| `inspect_state` | `docker inspect` Running/Pid/Image |
| `bound_executor_container_id` | bind_executor 实际使用的 ID（必须 == container_id） |
| `workspace_host_path` | Attempt workspace |
| `workspace_container_path` | 固定 `/workspace` |
| `in_container_identity` | 容器内写入的文件（含 execution/attempt/token 与 container_id 自证） |
| `image_ref` | tag + 可选 digest |
| `security_profile_digest` | 记录 cap/network/user/read-only 等摘要 |

校验：`bound_executor_container_id == inspect.Id` 且与 attempt 行一致；否则失败，不标 SUCCEEDED。

---

## 9. 故障恢复设计

### 9.1 Provision 幂等

- 键：`(attempt_id, fencing_token)`。  
- 重复 provision：若已有 Running 且 inspect 确认 → 返回同一 container_id；若 Dead/缺失 → 重建并更新行。  
- **禁止**同一 attempt 并行 create 出两个 Running 容器（条件更新 + name 唯一）。

### 9.2 Teardown 幂等

- `teardown_confirmed` 标志；重复调用：inspect 已无则成功；有则 kill/rm 再确认。

### 9.3 Orphan 扫描

- 标签：`label=ifb.execution_id` / `ifb.attempt_id`。  
- 定期：列出带标签容器，对照 DB；无主/attempt 终态/超时 → kill+rm。

### 9.4 服务重启恢复

- 启动时：加载非终态 attempt → inspect；Running 且 lease 有效可续跑或统一 reclaim 策略（V1 建议：**统一 reclaim** 更简单安全）。  
- 无 DB 行的 ifb 容器 → orphan 清理。

### 9.5 镜像不存在 / 拉取失败

- `image_missing` / `image_pull_failed` → attempt FAILED；`require_docker` 不降级。  
- 生产优先 digest；拉取策略与超时可配置。

### 9.6 Engine 不可用

- `docker_unavailable`；按 mode：require→失败；allow_local→审计后 local；local_only→本来无 Docker。

### 9.7 LLM 网络 vs `network=none`

| 方案 | 说明 |
| --- | --- |
| **推荐 V1** | 容器 `network=none`；**LLM API 在宿主机 Worker 侧**调用，工具命令在容器内；密钥不进容器 |
| 备选 | 显式 `sandbox_network=bridge` + 出站白名单/代理（扩大攻击面，须审计） |
| 禁止 | 为「方便」默认打开任意出网或把长期云密钥打进容器 env |

---

## 10. 与 B1 / B4 / B2

| 系统 | 约束 |
| --- | --- |
| B1 | enqueue Gate + claim Gate；provision **在 claim Gate 之后** |
| B4 | 状态机不改；容器/attempt 失败 → execution 终态 → complete |
| B2 | 只影响 artifact 产生环境 |

---

## 11. Windows 10 + Docker Desktop

- UT：mode、fencing、禁降级。  
- 真隔离签收：**Linux+Docker CI**。  
- Windows `require_docker`：Engine 不可用或策略拒绝 → 失败；不得假 PASSED。  
- Desktop 仅可选开发冒烟。

---

## 12. 下一步

审查本修订版 + 更新后的 Implementation / Test / Known Limitations。  
**批准前禁止编码。**
