# B3.1b Docker Runtime — 实施计划（C1 Round3 · 待复核）

> 角色：Agent A（Plan Author）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> Round3：**CONDITIONAL APPROVAL** · C1 本轮：**Round3 定向修订**  
> 本版状态：`C1_ACL_DECISION_READY_FOR_REVIEW`（C1 上下文：`C1_CONDITIONAL`）  
> **禁止：** 产品代码、Migration、真实 Docker、takeover 合入、宣布 C1/#3 关闭  

配套：[`B3_1B_WORKER_LEASE_SPEC.md`](./B3_1B_WORKER_LEASE_SPEC.md) · [`B3_1B_RECLAIM_OPERATION_SPEC.md`](./B3_1B_RECLAIM_OPERATION_SPEC.md) · [`B3_1B_DOCKER_OPERATION_BROKER.md`](./B3_1B_DOCKER_OPERATION_BROKER.md) · [`B3_1B_ACL_DECISION_TABLE.md`](./B3_1B_ACL_DECISION_TABLE.md) · [`B3_1B_DEPENDENCY_MAP.md`](./B3_1B_DEPENDENCY_MAP.md) · [`B3_1B_SECURITY_TEST_MATRIX.md`](./B3_1B_SECURITY_TEST_MATRIX.md) · [`B3_1B_DOCKER_INSPECT_MAPPING.md`](./B3_1B_DOCKER_INSPECT_MAPPING.md) · [`B3_1B_HOST_IO_BOUNDARY.md`](./B3_1B_HOST_IO_BOUNDARY.md) · 冻结 [`B3_KNOWN_LIMITATIONS.md`](./B3_KNOWN_LIMITATIONS.md)

**贯穿边界：** B3.1a CONDITIONAL PASS = 执行安全**基础设施**；本计划描述真实 Docker **执行能力**设计，未实现、未 Live 验收。

**C1 Round3：** GAP-L2/L3/L4 设计已交审 → Agent B：**C1_CONDITIONAL**。  
**阶段一：** ACL-R2 补丁（Execution 状态枚举 + mutate 终态统一接线）→ 交 Agent B 再审。  
条件 #3 **尚未**自行宣布关闭。  
**不**启动 Broker/Credential 产品代码；**不**合入 takeover。

---

## 0. 修订摘要

| 主题 | 修订要点 |
| --- | --- |
| 既有 C1 | Lease / Reclaim Op / 锁内时钟 / Permit !expired / AuthZ |
| **GAP-L2** | Docker Operation Broker；禁止迟到 Docker 副作用 |
| **GAP-L3** | Worker Credential 签发/验签/撤销/范围契约 |
| **GAP-L4** | `BOUND_STOPPED` / `DISCOVERED_STOPPED` / `ABSENT_CONFIRMED` |
| 测试 | L-L-21…27 |

---

## 1. 最小目标（不变）

合法 Owner 持有效 token：Provision → 固定 boot start → live inspect Baseline → arm → DockerToolExecutor（串行）→ 确认停止后终态 → STOP_FAILED 禁交付。

非目标：B4 跨进程 Queue claim 证明、完整 Orphan Scanner、脏盘自动回滚、默认外网、Windows Live 签收。

---

## 2. 标识分层与 Attempt / Queue（Round2 保留 + Round3 扩展）

### 2.1 标识分层

| 标识 | 层 | 形态 | 角色 |
| --- | --- | --- | --- |
| `Assignment.dispatch_attempt_id` | 外部调度 | `disp_{hex}` | B4 调度轮次；**不是** Attempt PK |
| Queue `delivery_id` | 外部投递 | **=** `dispatch_attempt_id` | File Queue 幂等投递键 |
| Queue Job / Task id | 外部任务 | stamp 后 task id | 平台 Task 行 |
| `agent_executions.id` / `execution_id` | 业务 Execution | `aex_…` | 一次平台 Agent Execution |
| `execution_attempts.id` / `attempt_id` | 逻辑 Attempt | `att_…` | **唯一**运行时执行权载体 |
| `attempt_generation` | 逻辑执行 generation | 创建时写入、**同行不可变** | 业务世代 fencing；**不是** Worker 所有权 |
| `claim_owner` | Worker 实例 ID | 字符串 | 当前拥有执行权的 Worker |
| `claim_epoch` | Worker 所有权版本 | 单调整数 | 每次成功接管 / 首次 Claim **递增** |
| `claim_token` / `claim_token_hash` | 执行凭证 | 明文仅内存；DB 存 hash | 每次所有权转移重新生成；禁普通日志 |
| `claim_lease_until` | Claim Lease 截止 | ISO UTC | NULL≡过期；仅锁内服务端写入 |
| `claim_heartbeat_at` | 最近续租 | ISO UTC | 审计 |
| `reclaim_operation_id` / `reclaim_owner` / `reclaim_epoch` / `reclaim_token_hash` / `reclaim_lease_until` | Reclaim Op | 见 Reclaim Spec | **≠** claim_* |
| `bound_container_id` | 真实 Container | Docker ID | |
| `workspace_key` | 协调键 | `exec/{execution_id}` | |

**硬约束：** `dispatch_attempt_id` ≠ `att_*`；`attempt_generation` ≠ `claim_epoch` ≠ `reclaim_epoch`。  
**细则：** [`B3_1B_WORKER_LEASE_SPEC.md`](./B3_1B_WORKER_LEASE_SPEC.md) · [`B3_1B_RECLAIM_OPERATION_SPEC.md`](./B3_1B_RECLAIM_OPERATION_SPEC.md)

### 2.2 ER（保留）

```text
Assignment 1 ──* (dispatch rounds via dispatch_attempt_id)
Queue delivery_id (== dispatch_attempt_id) 1 ── 0..1 Job active lease
agent_executions 1 ──* execution_attempts
execution_attempts 1 ── 0..1 bound container
execution_attempts.queue_delivery_id  UNIQUE
execution_attempts N ── 1 workspaces(workspace_key)
integration_runs 1 ──* patches  (Apply 另树；方案 B)
```

### 2.3 `attempt_generation`（保留决定）

每行不可变；业务重试 → 新行 + gen+1；Reclaim / resume / takeover **不**改 generation。  
`UNIQUE(execution_id, attempt_generation)` 保留。

### 2.4 三概念分离（保留）

Queue delivery 重复投递 ≠ 逻辑 Attempt 重试 ≠ Worker claim fencing（现由 claim_epoch/token 承担）。

### 2.5 Attempt 创建（保留时机；入口改用路由）

**仍在 Worker 入口创建 Attempt（Enqueue 不插 Attempt、不 create 容器）。**

```text
fn ensure_attempt_for_job(job):
  delivery_id = job.delivery_id          # == dispatch_attempt_id
  execution_id = job.payload.agent_execution_id
  assert execution_id and delivery_id else FAIL_CLOSED(job)

  existing = SELECT * FROM execution_attempts
             WHERE queue_delivery_id = delivery_id
  if existing:
    return existing   # 绝不因重复投递 INSERT 第二行
  # INSERT PENDING + UNIQUE(queue_delivery_id)；冲突则 SELECT 胜者
  …
```

**入口不得再盲目 `claim_attempt`：**

```text
fn run_docker_job(job):
  att = ensure_attempt_for_job(job)
  outcome = route_ownership(att, worker_id, lease_evidence)
  # route → claim_attempt | resume_attempt | takeover_attempt | reject
  if not outcome.ok: FAIL_CLOSED; return   # 零 Docker create/start
  # outcome 携带 (claim_owner, claim_epoch, claim_token) 仅在内存 / 安全存储
  run_with_claim(att, outcome.claim)
```

同 delivery 重复投递 → 同一 Attempt 行；新业务重试 → **新** delivery_id + 新 Attempt。

### 2.6 FAILED 恢复政策（明确决定）

| Attempt 状态 | 同 delivery 重复投递 | 决策 |
| --- | --- | --- |
| SUCCEEDED / STOP_FAILED / CANCELLED | **永久禁自动重执行** | Job ACK/skip；不 create；不新 Writer |
| FAILED | **同 delivery 禁止自动重跑** | 记审计；须**新** delivery_id + 新 Attempt（新业务轮次）才可再执行 |
| RECLAIMING | 不创建第二执行权 | 加入/继续停止确认流程（见 §3） |
| PENDING…RUNNING | 见 §3 状态表 | claim / resume / takeover |

**决定理由：** 同 delivery 重跑 FAILED 易在脏 Workspace / 半绑定容器上双写；B3.1b 选择 fail-closed，业务重试走新 delivery。

---

## 3. P0：Worker Ownership Fencing + Resume / Takeover（GAP-C4 / A2）

### 3.1 四类操作（职责分离）

| 操作 | 何时 | 做什么 | **禁止** |
| --- | --- | --- | --- |
| `claim_attempt` | 仅 `PENDING` | CAS → CLAIMED；设 owner；`claim_epoch=1`；新 `claim_token` | 对非 PENDING 调用（基线已如此） |
| `resume_attempt` | 同 Owner + token；**若 lease 过期必须先 Renew 成功** | 续跑；不轮换 claim token | 过期未 Renew 发 Tool |
| `takeover_attempt` / `fence_for_reclaim` | 授权 Worker + LeaseProof + 锁内过期 | 写 `reclaim_*`；作废 claim token；→ RECLAIMING | 无 reclaim 身份的安装 |
| `continue_reclaim` / `install_new_claim_owner` | 当前 `reclaim_owner`+token+epoch+rop | 见 Reclaim Spec；安装绑定 stop 证据 | 旧 claim_owner 默认 Reclaimer |
| `takeover_reclaim_operation` | Reclaimer lease 过期后 CAS | 轮换 reclaim token/epoch；可复用 stop 证据 | 仅见 RECLAIMING 即安装 |
| `renew_worker_lease` | Claim Owner 心跳 | **锁内**单次 now；RECLAIMING 禁 | 锁外取 now |

**C1 硬原则：** 过期≠执行权；过期可 Renew，未 Renew 禁 Tool；安装必须绑定 Reclaim Op。

### 3.2 全状态表

| 状态 | 同一 Owner 恢复 | 新 Owner 接管 | 处理要求 |
| --- | --- | --- | --- |
| PENDING | 首次 `claim_attempt` | 竞争 Claim；CAS 仅一胜 | 败者零 Docker |
| CLAIMED | `resume_attempt`（owner+token 匹配） | 证明 Lease 失效 → `takeover_attempt` | 禁止双 Worker |
| PROVISIONING | `resume` + `recover_container` | 先 fence 旧 Owner → reclaim 路径 → 再 recover | 容器归属可验证；UNKNOWN 不 create |
| RUNNING | `resume`（合法 Owner） | **必须**完整 takeover（含 reclaim 确认停） | 先确认旧执行停止 |
| RECLAIMING | 继续停止确认（持 reclaim hold） | **禁止**并行 takeover 完成 | 完成 stopped 或 STOP_FAILED |
| SUCCEEDED | 不执行 | 不执行 | 终态 |
| FAILED | 不自动恢复 | 不默认重用 | 新业务须新 delivery + 新 Attempt |
| STOP_FAILED | 不自动恢复执行 | 不允许 | Workspace 隔离；禁交付 |
| CANCELLED | 不执行 | 不执行 | 终态 |

### 3.3 Takeover / Reclaim（收口至双 Spec）

- Lease / 时钟 / Permit / 认证：[`B3_1B_WORKER_LEASE_SPEC.md`](./B3_1B_WORKER_LEASE_SPEC.md)  
- Reclaimer / 安装 CAS：[`B3_1B_RECLAIM_OPERATION_SPEC.md`](./B3_1B_RECLAIM_OPERATION_SPEC.md)

```text
WorkerCredential 验签 + LeaseProof + 锁内 claim lease 过期
→ fence_for_reclaim
→ 保留 Workspace 写保护
→ submit_docker_op(INTERRUPT) via Broker（绑定 rop+epoch）→ drain
→ typed persist_stop_evidence
→ （崩溃）takeover_reclaim：cancel 旧 dop → drain → …
→ install（rop+epoch+token + StopEvidence + 无 uncertain 副作用）
→ recover → Baseline → arm
```

**安全性质：** 旧 claim/reclaim token 失效后无法经 Broker 产生有效突变；未知副作用禁 install；锁内单次 now。

### 3.4 身份角色对照

| 角色 | 可否新 Tool | 可否写 Workspace |
| --- | --- | --- |
| 已失权旧 Worker（旧 token） | **否**（Permit DENY） | 不通过平台闸；旧 exec 可能仍写直至停确认 |
| 尚未停止的旧 Docker exec | N/A | 可能仍写 → 写保护保持 |
| 已确认停止的旧 Container | 否 | 写能力消失（策略上） |
| 持有新 token 的当前 Worker | 仅 RUNNING+armed 后 | 确认停且持锁后 |

旧 Worker 即使 attempt_id / generation / container_id **完全匹配**，缺当前 `claim_token`/`claim_epoch` → **DENY**。

### 3.5 Permit 同事务校验（GAP-C4 + H3）

```text
fn acquire_permit_and_open_tool(auth, req):  # 单 BEGIN IMMEDIATE
  BEGIN IMMEDIATE
    server_now = utc_now()                 # 锁内；本操作唯一权威时刻
    attempt_view = load_attempt_authorized_view(conn, req.attempt_id)
    assert attempt_view is not None else DENY("not_found")
    assert auth.worker_id == auth.authenticated_worker_id
    assert authorize_same_execution(
      auth, attempt_view.as_execution_view(), for_mutate=true)
    att = attempt_view.raw_attempt_row_for_cas()
    assert att.attempt_generation == req.generation
    assert att.claim_owner == auth.worker_id
    assert att.claim_epoch == req.claim_epoch
    assert const_eq(att.claim_token_hash, sha256(req.claim_token))
    assert att.bound_container_id == req.bound_container_id
    assert att.tools_armed == 1 and att.status == 'RUNNING'
    assert not is_claim_lease_expired(att, iso_utc(server_now))  # 强制
    assert count_inflight(att.id) == 0
    INSERT tool_operations(… RUNNING …)
    UPDATE workspaces … active write …
  COMMIT
```

**强制：** Lease 过期 → DENY（须先 `renew_worker_lease`）。非可选。  
任意失败 → **DENY**；零 docker exec。

**禁止：**

```text
count_inflight_tools()   # 事务外
→ sleep / network
→ acquire_permit()
→ insert_tool_op()
```

SQLite `BEGIN IMMEDIATE` 获取写锁后，并发第二请求在同库串行；结合 `inflight==0` 断言与（计划）唯一约束，仅一请求进入可执行态。

---

## 4. P0-B / GAP-B3：容器恢复三态

### 4.1 create / bind（Round2 保留）

确定性 Name `b3-{attempt_id}-g{generation}` + labels；create → bind CAS；CAS 失败 stop+remove。

### 4.2 `recover_container` 三态

```text
enum DiscoverResult: FOUND | NOT_FOUND | UNKNOWN

fn docker_get_by_name(name) → DiscoverResult + optional container
  try:
    c = client.containers.get(name)
    return FOUND(c)
  except NotFound:
    return NOT_FOUND
  except (APIError, Timeout, ConnectionError, JSONDecodeError, …):
    return UNKNOWN(reason)

fn docker_list_by_labels(labels) → DiscoverResult + list
  try:
    xs = client.containers.list(all=True, filters=…)
    return FOUND_LIST(xs)  # 空列表在成功响应下 → 语义 NOT_FOUND
  except …:
    return UNKNOWN(reason)
  # 禁止：except Exception: return []
```

| API | 成功空 / NotFound | timeout / daemon down / 403 / parse error |
| --- | --- | --- |
| Get | NOT_FOUND | **UNKNOWN** |
| List | 空列表 → NOT_FOUND（仅当 HTTP 成功） | **UNKNOWN** |
| Inspect | NotFound → NOT_FOUND | **UNKNOWN** |

```text
fn recover_container(att):
  name_r = docker_get_by_name(expected_name)
  label_r = docker_list_by_labels(…)
  if name_r is UNKNOWN or label_r is UNKNOWN:
    audit(reason); forbid create/start/arm; keep safe state; return UNKNOWN
  candidates = dedupe(…)
  if len==0: return NOT_FOUND      # 唯一允许 NEED_CREATE
  if len>1: isolate; return UNSAFE
  … labels match → CAS bind → FOUND
```

**仅 `NOT_FOUND` → NEED_CREATE。**  
**UNKNOWN →** 不第二容器、不 start Runtime、不 arm、保留 Attempt/Workspace 安全态、可审计失败原因。

---

## 5. P0-C：旧 exec 与写保护（Round2 保留，衔接 fencing）

原则不变：`DB 执行权失效 ≠ 进程停止 ≠ 写能力消失`。

Reclaim / takeover：`tools_armed=0` + token 失效 → 杀进程 → inspect 确认 → **才**释写锁 → **才**新 token / 新 Writer。

Tool 超时：确认 exec 停后才 `release_permit`；否则升 reclaim / STOP_FAILED。

编码强制：修订今日 `reclaim_attempt`「先清写标再 interrupt」顺序。

---

## 6. P0-D / E：方案 B 与终态（Round2 保留）

- Agent：`sandboxes/{execution_id}/workspace` / `exec/{execution_id}`  
- Apply：`integrations/{run_id}/workspace` / `integ/{run_id}`  
- stop confirmed → Artifact RO → **才** SUCCEEDED → Gate → Delivery  
- 未确认 → STOP_FAILED；remove 失败且已停 → `remove_pending`（不伪装清理完成）

---

## 7. P1-F / G / H

- Inspect：见更新后 `B3_1B_DOCKER_INSPECT_MAPPING.md`（GAP-F4）。  
- Host I/O：Round2 已关；本轮不改除非边界变化（无）。  
- ToolExecutor：§3.5 原子事务 + §5 超时持锁。

### 7.1 执行阶段（docker exec 仅在事务成功后）

```text
claim = acquire_permit_and_open_tool(req)  # §3.5
if not claim.ok: return DENY
try:
  session = docker_exec(…)
  … timeout/cancel → kill → confirm stop → 才 finalize+release …
  assert still_same_epoch_token_container else DISCARD
finally:
  …
```

| 规则 | 要求 |
| --- | --- |
| 校验 | attempt_id / generation / owner / epoch / token / container / armed / RUNNING / inflight=0 |
| 并发 | 同 Attempt max_inflight=1，**同事务** |
| 旧 token | 必 DENY（R3-01/02/03/13） |
| 输出限制 | `max_output_bytes` + `wall_timeout_s` |

---

## 8. 状态机（汇总）

```text
PENDING --claim--> CLAIMED --provision--> PROVISIONING --arm--> RUNNING
RUNNING --work+stop--> SUCCEEDED
RUNNING|CLAIMED|PROVISIONING --takeover fence--> RECLAIMING
RECLAIMING --confirmed stop--> PROVISIONING(new owner) → … → RUNNING
RECLAIMING --unconfirmed--> STOP_FAILED
* --fail--> FAILED   (同 delivery 不自动重跑)
```

**非法：** 未 `stopped_confirmed` → SUCCEEDED；旧 token 新 Tool；UNKNOWN recover → NEED_CREATE。

---

## 9. Migration（仅计划，本轮 **0** 实施）

| 变更 | 用途 |
| --- | --- |
| `queue_delivery_id TEXT UNIQUE` | Job↔Attempt 幂等 |
| claim：`claim_epoch` / `claim_token_hash` / `claim_lease_until` / `claim_heartbeat_at` | Claim Lease |
| reclaim：`reclaim_operation_id` / `reclaim_owner` / `reclaim_epoch` / `reclaim_token_hash` / `reclaim_lease_until` / `stop_confirmed_*` | Reclaim Op |
| `baseline_*` / `cleanup_state` / tool_op `bound_container_id` / inflight 唯一 | 其余 |

**本轮 Migration = 0。**

---

## 10. SDK / CI（保留）

官方 `docker` SDK；缺依赖/daemon → fail-closed；Mock ≠ DOCKER_PASS；Live 仅 Linux+Docker。

---

## 11. Round2 GAP 处理结果

| GAP | Round3 处理 |
| --- | --- |
| A1 | 保持关闭（ER / delivery UNIQUE） |
| **A2** | **关闭（设计）**：§2.5–2.6 + §3 全状态表 + claim/resume/takeover/reclaim |
| A3/A4 | 保持关闭 |
| B1/B2 | 保持关闭 |
| **B3** | **关闭（设计）**：§4.2 FOUND/NOT_FOUND/UNKNOWN |
| C1–C3 | 保持关闭（进程侧） |
| **C4** | **关闭（设计）**：§3 fencing + §3.5 Permit |
| D*/E*/G* | 保持关闭 |
| F1/F2 | 保持；**F4** → Inspect 文档补齐 |
| H1/H2 | 保持；**H3** → §3.5 原子事务 |
| T1 | 保持；**T2** → Matrix R3-01…16 |
| L1 / C1-G* | 保持二次修订设计关闭 |
| **GAP-L2** | Broker 文档（待实现+L-L-21…23） |
| **GAP-L3** | Credential 契约（待实现+L-L-24） |
| **GAP-L4** | 停止证据类型（待实现） |
| **C1 条件 #3 ACL** | `B3_1B_ACL_DECISION_TABLE.md` 定向修订；**待 B 复核** |

**仍未验证：** L-L/R3/NEW 全部 NOT_RUN；B4 跨进程；Orphan Scanner；真镜像 Live。

---

## 12. 本轮声明（阶段一 ACL）

- 接受 Agent B 结论：**C1_CONDITIONAL**（≠ B3.1b 正式开发批准；≠ C1_CLOSED）  
- 产品代码：**0** · Migration：**0** · Docker Live：**未执行** · 测试：**NOT_RUN**  
- 冻结 Known Limitations：**未修改**  
- 本阶段状态：`C1_ACL_DECISION_READY_FOR_REVIEW`  
- **禁止：** takeover/Reclaim 安装合入；Broker/Credential 产品代码（待 ACL 复核 + 总审批）  
- 交 Agent B 复核 ACL 决策表  
