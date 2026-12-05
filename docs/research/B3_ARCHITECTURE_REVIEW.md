# B3 Docker Sandbox — 架构梳理（收尾修订版）

> 日期：2026-12-05 · Agent A（Developer）  
> 基线：`0399299a149b2c083d98b8856436b559720cac6e`  
> 状态：**主体认可 · 尚未批准 B3.0 编码** · **禁止改产品代码**  
> 决策摘要见 [`B3_ARCHITECTURE_DECISIONS.md`](./B3_ARCHITECTURE_DECISIONS.md)

---

## 0. Runtime / ToolExecutor 边界（扩大）

### 0.1 Docker 模式下：全部项目操作经 ToolExecutor

| 操作 | 必须经 ToolExecutor → Attempt 容器 | 禁止 |
| --- | --- | --- |
| 项目文件读 | ✅ `docker exec`/容器内 API | 宿主机 `open`/`Path.read` 直接读 workspace |
| 项目文件写 | ✅ | 宿主机写 workspace |
| Shell / 测试 / 构建 | ✅ | 宿主机 `subprocess` 对 workspace |
| Git | ✅ 容器内 git，**或**经明确授权的平台接口（非 Agent 随意宿主机 git） | Agent 直接宿主机 git 改工作树 |
| LLM / Policy / DB / Queue | 宿主机 | — |

规则：

- Agent Runtime **不保留**可直接访问项目 Workspace 的备用工具（无「fallback LocalEnvironment 读写仓」）。  
- ToolExecutor 是 docker 模式下**唯一**项目 I/O 与命令出口。  
- 每次调用校验 `attempt_id` + `attempt_generation` + `bound_container_id`。  
- API Key / 平台长期凭据不进容器；无 Docker Socket。

### 0.2 现有差距（须改造，非已支持）

`run_agent` + `SafeLocalEnvironment` 今日可在宿主机 cwd 读写执行；平台强制 local。  
B3 必须：注入仅容器后端的 ToolExecutor；拆除/禁用 docker 模式下宿主机 workspace 文件 API 与 Shell 备用路径。

---

## 1. Claim 后 Provision 时序

```text
Outbox/事务序（§7）→ Attempt PENDING + generation
→ Claim → Gate → CLAIMED
→ resolve mode 身份持久化
→ provision (PROVISIONING→RUNNING) + 安全 baseline inspect
→ bind ToolExecutor → Agent(host) + 全量项目操作(container)
→ 终态(generation) → Artifact 绑定 → B4 complete → teardown
```

---

## 2. Fencing 与工具竞态（不仅「调用前检查一次」）

### 2.1 字段与生命周期

| 字段 | 含义 |
| --- | --- |
| `executions.current_generation` | Execution 上单调整数；分配 Attempt 时 `UPDATE … SET current_generation=current_generation+1 RETURNING`（或等价事务） |
| `attempts.attempt_generation` | 创建时写入的代际；**永不改写**（身份不可变） |
| `attempts.status` | 含 `RECLAIMING` / `STOP_FAILED` 等 |
| `attempts.fence_epoch` 或依赖 status | Reclaim 时原子把 Attempt 标为不可执行 |

创建 Attempt：在同一事务内递增 Execution.`current_generation`，新 Attempt 的 `attempt_generation :=` 该值。

### 2.2 Reclaim 原子失效

单事务（或立即条件更新）：

```text
UPDATE attempts SET status='RECLAIMING', …
 WHERE id=? AND attempt_generation=? AND status IN ('CLAIMED','PROVISIONING','RUNNING');
```

成功后：该 generation 的 ToolExecutor / 续租 / Artifact 登记 / 终态提交 **全部**以 `WHERE attempt_generation=? AND status IN (允许集)` 失败。

### 2.3 与工具调用同步

1. **调用前**：条件读/短事务确认 status∈可执行且 generation 匹配。  
2. **执行中**：`docker kill` 终止容器 → 正在跑的 `docker exec` 失败返回；Executor 将结果标为 `fenced_aborted`，**禁止**当作成功 Artifact。  
3. **调用后提交前**：再次条件更新（CAS）写结果；失败则丢弃。  
4. **旧 Worker**：续租拒绝；终态/B4 回调带旧 generation → rowcount=0 忽略；Artifact 插入带 generation 且 Apply 侧校验（§3）。

不能仅依赖「exec 前检查一次」；必须：**DB fence + 杀容器打断飞行中命令 + 提交前 CAS + Apply 拒绝旧 Artifact**。

---

## 3. Artifact ↔ Attempt 绑定

每条 Artifact（及衍生 Patch 引用）记录：

- `execution_id`  
- `attempt_id`  
- `attempt_generation`  

交付规则：

- 仅 **当前有效且 SUCCEEDED** 的 Attempt 的 Artifact 可进入交付/Apply 候选。  
- 旧 Attempt、FAILED、CANCELLED、TIMED_OUT、**STOP_FAILED** 的 Artifact：**不得**进入当前交付流程。  

**B2：** Apply 增加「Artifact 所属 Attempt 必须成功且为 Execution 当前交付代」校验；**不改变**既有 Policy 授权与 Patch 内容验证语义。

---

## 4. Orphan Scanner 并发保护

禁止：单次 DB 查询 → 直接 `rm` 容器。

流程：

1. 列出带 `ifb.*` 标签容器。  
2. **Provision lease / 认领**：对候选行 `UPDATE … status=PROVISIONING/RUNNING AND orphan_claim_token=NULL` 条件占有，或跳过 `PROVISIONING` 且 `updated_at` 新鲜的行。  
3. 二次校验：再读 DB + `docker inspect`；确认无主 / 已终态 / 超时。  
4. 二次确认后 kill+rm；写 Audit。  
5. 服务重启：`PROVISIONING` 中间态 → 超时则 reclaim；有容器无行 → 标签清理；有行无容器 → FAILED/对账。

Provision 与 Scanner 并发：靠状态机 + lease/CAS，Scanner 不得杀掉仍持有有效 provision lease 的 Attempt。

---

## 5. 安全基线（工具启动前门禁）

create/start 后、**任何项目工具命令前**，`docker inspect` 必须满足：

| 项 | 要求 |
| --- | --- |
| User | 非 root（按策略） |
| CapDrop | 含 ALL |
| Privileged | false |
| ReadonlyRootfs | **true**（V1 强制） |
| Tmpfs | `/tmp`、`/var/tmp` 受限（noexec/nosuid + size） |
| Mounts | **仅** Attempt workspace 白名单（+ 只读工具二进制若需要） |
| Socks | 无 docker.sock |
| SecurityOpt | 含 `no-new-privileges`；seccomp 非 unconfined |
| Env | 无平台长期凭据 |

**任一失败 → 不得启动项目工具**；Attempt FAILED；teardown。

---

## 6. Execution / Attempt / Queue 与 Outbox

### 6.1 事务顺序（修订 E1/E3/E4）

**采用 Transactional Outbox（或等效持久化投递）：**

1. 同一 SQLite 事务：写 Execution/Attempt（PENDING）+ 插入 `outbox` 行（payload、idempotency_key）。  
2. 提交事务。  
3. Outbox dispatcher 投递 Queue；成功则标记 outbox `sent`；失败重试。  
4. **禁止**「先 enqueue 再写 DB」导致有 job 无 attempt。

| 场景 | 处理 |
| --- | --- |
| 重复投递 | Queue `delivery_id`/idempotency = outbox key；enqueue 幂等 |
| 进程崩溃于 commit 后、send 前 | 重启扫描 outbox `pending` |
| Job 丢失 | outbox 已 sent 但对账无 job → 按策略重投或 FAILED |
| 长期未 Claim | 超时扫描 → cancel/FAILED + 审计（无容器） |

### 6.2 STOP_FAILED → B4

- Execution `STOP_FAILED` → `complete_assignment_from_execution` 映射为 Assignment **FAILED**（或文档化的等价失败态），`failure_reason=stop_failed` / `docker_kill_failed`。  
- **不**新增 B4 状态字面量；**不**改 READY/QUEUED/RUNNING/SUCCEEDED 语义。

完整转换表见 Decisions 文档附录；核心：CLAIMED / PROVISIONING / RUNNING / RECLAIMING / STOP_FAILED + B4 回调幂等。

---

## 7. 下一步

见 Decisions；**批准前禁止 B3.0 编码。**
