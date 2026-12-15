# B3.1b — Worker Lease 规格（C1 第二次修订）

> 角色：Agent A（Architecture Author）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> Round3：CONDITIONAL APPROVAL · C1 修订轮次：**Round3（GAP-L2/L3/L4）**  
> 本版状态：`C1_ACL_DECISION_READY_FOR_REVIEW`（C1 上下文：`C1_CONDITIONAL`）  
> **本轮：** ACL-R2 配套同步 · 产品代码 0 · Migration 0 · Docker Live 未执行 · 测试 NOT_RUN · 冻结 Limitations **未改**  
> 配套：[`B3_1B_ACL_DECISION_TABLE.md`](./B3_1B_ACL_DECISION_TABLE.md) · [`B3_1B_RECLAIM_OPERATION_SPEC.md`](./B3_1B_RECLAIM_OPERATION_SPEC.md) · [`B3_1B_IMPLEMENTATION_PLAN.md`](./B3_1B_IMPLEMENTATION_PLAN.md) · [`B3_1B_DEPENDENCY_MAP.md`](./B3_1B_DEPENDENCY_MAP.md) · [`B3_1B_SECURITY_TEST_MATRIX.md`](./B3_1B_SECURITY_TEST_MATRIX.md)

**硬原则：**

1. Lease 过期**仅**打开 Reclaim 大门；**不**直接授新执行权。  
2. 过期 Owner **可以**自救 Renew；**未成功 Renew 前不得**发新 Tool（Permit 强制）。  
3. 所有权威时间在 **`BEGIN IMMEDIATE` 内**单次读取。  
4. Reclaimer 身份见独立 [`B3_1B_RECLAIM_OPERATION_SPEC.md`](./B3_1B_RECLAIM_OPERATION_SPEC.md)；**无** `is_designated_reclaimer()`。

---

## 1. 范围与非目标

| 在范围内 | 不在范围内 |
| --- | --- |
| Claim Lease / Renew / 过期 / Takeover 准入 | B4 Dispatcher lease 语义变更 |
| 与 Reclaim Operation / Permit 对齐 | Orphan Scanner 产品化 |
| Worker 认证与范围授权（V1 威胁模型） | 修改 B1/B2/B4 验收；改冻结 Limitations |
| | 本轮 Migration / 编码 |

---

## 2. 持久化数据（Claim 侧）

字段在 `execution_attempts`（计划 Migration；本轮 0）。

### 2.1 分组

| 分组 | 字段 |
| --- | --- |
| Attempt 业务 | `id`, `execution_id`, `attempt_generation`, `queue_delivery_id`, `workspace_key`, `status`, `bound_container_id`, … |
| Claim 所有权 | `claim_owner`, `claim_epoch`, `claim_token_hash`, `claim_heartbeat_at`, `claim_lease_until`, `tools_armed` |
| Reclaim Op | 见 Reclaim Spec（`reclaim_operation_id`, `reclaim_owner`, `reclaim_epoch`, `reclaim_token_hash`, `reclaim_lease_until`, …） |

`attempt_generation` ≠ `claim_epoch` ≠ `reclaim_epoch`。

### 2.2 Claim 字段

| 字段 | 类型 | 空值语义 | 更新条件 |
| --- | --- | --- | --- |
| `claim_owner` | TEXT | NULL=无 Owner | claim / install_new_claim_owner |
| `claim_epoch` | INTEGER NOT NULL DEFAULT 0 | 0=未 Claim | claim→1；每次安装新 Owner +1 |
| `claim_token_hash` | TEXT | NULL=已失效/未发放 | claim/install 写入；fence 置 NULL |
| `claim_heartbeat_at` | TEXT ISO UTC | NULL=从未 | claim/renew；非过期权威 |
| `claim_lease_until` | TEXT ISO UTC | **NULL ≡ 已过期**（统一谓词） | 仅服务端写入 now+TTL |
| `status` / `tools_armed` | 见状态机 | | fence→RECLAIMING, armed=0 |

明文 token 仅内存；禁日志 / 工具输出 / API 错误体。

### 2.3 常量

| 常量 | V1 |
| --- | --- |
| `LEASE_TTL_SECONDS` | 60 |
| `HEARTBEAT_INTERVAL_SECONDS` | 20 |
| `MIN_TTL` / `MAX_TTL` | 15 / 300 |

---

## 3. 权威时钟（C1-G1 / G2）

### 3.1 V1 决定（写死）

| 项 | 规定 |
| --- | --- |
| 时间源 | 托管 **PlatformDB 连接的控制面进程** OS UTC 壁钟：`utc_now()` → `iso_utc`（与基线 `timeutil` / `dispatcher_lease` 同模式） |
| 多进程 | V1 假设控制面进程与 DB 同可信主机集群，NTP 同步；**不**引入 SQLite `datetime('now')` 作为第二权威 |
| Worker 自报时间 | **禁止**参与任何比较或写入 |
| 回拨检测 | V1 **不做**复杂回拨护栏算法。安全假设：控制面主机时钟由运维保证单调向前。若实现层检测到 `utc_now()` 抛错或返回非 aware-UTC → **fail-closed**。刻意不声称「已有未定义平台护栏」 |
| 跨主机极端 skew | 接受为 V1 运维风险；不在 Worker 间互相同步壁钟 |

（待日后 Limitations 收录的边界：多活跨区壁钟；本轮不改冻结正文。）

### 3.2 事务内单次读取（强制模板）

```text
BEGIN IMMEDIATE
  server_now = utc_now()          # 必须在锁内；本操作唯一权威时刻
  now_iso = iso_utc(server_now)
  … 比较旧 lease（用 now_iso）…
  … CAS 状态转换 …
  … 新 lease_until = iso_utc(server_now + ttl)  # 同一 server_now，禁止再调 utc_now()
COMMIT
```

适用于：`renew_worker_lease`、`fence_for_reclaim` / `takeover_attempt`、`install_new_claim_owner`、`renew_reclaim_lease`、`takeover_reclaim_operation`。

**禁止：** 锁外取 `server_now`；同逻辑操作内第二次 `utc_now()` 用于权威比较/写入。

### 3.3 过期谓词

```text
fn is_claim_lease_expired(row, server_now_iso) -> bool:
  if row.claim_token_hash is NULL: return True
  if row.claim_lease_until is NULL: return True   # NULL ≡ 已过期
  return row.claim_lease_until < server_now_iso   # 严格 <；相等 = 未过期
```

---

## 4. Heartbeat / Renew

### 4.1 谁能发送

当前 `claim_owner` + 匹配 `claim_epoch` + 明文 claim token；`status ∈ {CLAIMED, PROVISIONING, RUNNING}`。  
**禁止：** RECLAIMING 及一切终态。

### 4.2 伪代码

```text
fn renew_worker_lease(db, *, auth: WorkerAuthContext, attempt_id,
                      claim_epoch, claim_token, requested_ttl_s=None):
  assert auth.worker_id == auth.authenticated_worker_id else DENY("spoof")
  token_hash = sha256(claim_token)
  ttl = clamp(requested_ttl_s or LEASE_TTL_SECONDS, MIN_TTL, MAX_TTL)

  BEGIN IMMEDIATE
    server_now = utc_now()   # 锁内
    now_iso = iso_utc(server_now)
    attempt_view = load_attempt_authorized_view(conn, attempt_id)
    assert attempt_view is not None else DENY("not_found")
    assert authorize_same_execution(
      auth, attempt_view.as_execution_view(), for_mutate=true)
    assert attempt_view.attempt_status in ('CLAIMED','PROVISIONING','RUNNING')
    row = attempt_view.raw_attempt_row_for_cas()  # CAS 字段来自同事务视图；禁止二次按 ID 加载
    assert row.claim_owner == auth.worker_id
    assert row.claim_epoch == claim_epoch
    assert row.claim_token_hash is not NULL
    assert const_eq(row.claim_token_hash, token_hash)

    # V1：允许过期自救 Renew（token 仍有效时）
    new_until = iso_utc(server_now + ttl)
    UPDATE execution_attempts SET
      claim_lease_until = ?,
      claim_heartbeat_at = ?,
      updated_at = ?
    WHERE id=? AND claim_epoch=? AND claim_token_hash=?
      AND claim_owner=? AND status IN ('CLAIMED','PROVISIONING','RUNNING')
      AND updated_at=?
    assert rowcount=1 else DENY("cas_lost")
  COMMIT
  return OK(lease_until=new_until)
```

### 4.3 失败

| 失败 | 行为 |
| --- | --- |
| token/epoch/owner/status DENY | 停发 Tool |
| DB / 时钟失败 | fail-closed；不本地延期 |
| RECLAIMING | DENY |

---

## 5. Takeover 准入与 LeaseProof

### 5.1 LeaseProof（仅快照 / CAS，**不**代替认证）

```text
LeaseProof = {
  attempt_id,
  observed_claim_owner,
  observed_claim_epoch,
  observed_lease_until,  # 可 NULL
}
```

锁内校验：id/owner/epoch/until 与行一致；`is_claim_lease_expired(row, now_iso)`；`status` 可 fence；调用方 ≠ `claim_owner`。  
Proof **不含**可覆盖的 `now`；伪造时间无效。

### 5.2 谁可 Takeover（认证 + 授权）

见 §8。通过后调用 Reclaim Spec `fence_for_reclaim`（**不是**只改 status 而不写 reclaim_*）。

过期 → 仅进入 RECLAIMING + Reclaim Op；安装新 Claim Owner 见 Reclaim Spec §8。

### 5.3 Renew ↔ Takeover

同库 `BEGIN IMMEDIATE` 串行：续租拉长 until → takeover DENY；fence 成功 → renew DENY。

---

## 6. Permit 与 Lease（C1-G3 / G4）— **强制，非可选**

### 6.1 V1 统一策略

**过期 Owner 可先 Renew；未成功 Renew 前不得发起新 Tool。**

### 6.2 `acquire_permit_and_open_tool`（单事务）

```text
fn acquire_permit_and_open_tool(db, *, auth, req):
  BEGIN IMMEDIATE
    server_now = utc_now()   # 锁内
    now_iso = iso_utc(server_now)
    attempt_view = load_attempt_authorized_view(conn, req.attempt_id)
    assert attempt_view is not None else DENY("not_found")
    assert auth.worker_id == auth.authenticated_worker_id
    assert authorize_same_execution(
      auth, attempt_view.as_execution_view(), for_mutate=true)
    att = attempt_view.raw_attempt_row_for_cas()
    assert att.id == req.attempt_id
    assert att.attempt_generation == req.generation
    assert att.claim_owner == auth.worker_id
    assert att.claim_epoch == req.claim_epoch
    assert const_eq(att.claim_token_hash, sha256(req.claim_token))
    assert att.bound_container_id == req.bound_container_id
    assert att.tools_armed == 1
    assert att.status == 'RUNNING'
    assert not is_claim_lease_expired(att, now_iso) else DENY("lease_expired")
    inflight = COUNT tool_operations WHERE attempt_id=? AND status IN inflight_set
    assert inflight == 0
    INSERT tool_operations(… RUNNING …)
    UPDATE workspaces … active write …
  COMMIT
  # 仅此后 docker exec
```

**删除**一切「可选检 Lease」表述。

### 6.3 `resume_attempt`

```text
fn resume_attempt(...):
  assert claim owner + token match
  if is_claim_lease_expired(row, server_now_in_tx):
    r = renew_worker_lease(...)   # 必须成功
    if not r.ok: return DENY("must_renew_first")
  return OK  # 才允许进入可执行路径 / 发 Tool
```

过期未 Renew 直接 Tool → **DENY**（L-L-12）。

---

## 7. 边界场景（摘要）

| 场景 | 预期 |
| --- | --- |
| 合法心跳 | Renew OK |
| 旧 token/epoch 心跳 | DENY |
| 未过期 Takeover | DENY |
| 过期 + 授权 + proof | fence → Reclaim Op |
| 伪造 proof | DENY |
| 未授权 + 正确 proof | DENY（L-L-17） |
| 过期未 Renew 发 Tool | DENY |
| RECLAIMING 旧 claim_owner | 非 Reclaimer（Reclaim Spec） |
| STOP_FAILED | 禁自动接管 |
| 锁等待跨越到期 | 用锁内 now（L-L-11） |

---

## 8. Worker Credential 认证契约（GAP-L3）

本轮**不实现** Credential 系统；以下为可测试设计契约。

### 8.1 签发与验证

| 角色 | 职责 |
| --- | --- |
| **签发者** | 平台 Control Plane Credential Service（与 PlatformDB 同信任域）；私钥不出签发服务 |
| **验证者** | 处理 claim/renew/takeover/permit/Broker submit 的控制面 API（每次敏感操作验签） |
| **持有者** | Worker 进程内存；禁写入 Job 日志 / 工具输出 |

### 8.2 Credential 内容（逻辑字段）

```text
WorkerCredential = {
  worker_id: str,              # 全局唯一；签发时绑定，不可由持有者改
  tenant_id: str,
  project_ids: set[str],       # 可操作项目
  roles: set[str],             # worker | scheduler | reclaim_operator | scanner
  not_before: utc,
  not_after: utc,
  key_id: str,                 # 签发密钥版本
  jti: str,                    # 凭证唯一 id（撤销列表键）
  signature: bytes,            # Ed25519（V1）或平台等价签名
}
```

### 8.3 真实性验证 + 运行时身份绑定

```text
fn verify_worker_credential(raw, runtime_identity) -> WorkerAuthContext | DENY:
  # runtime_identity 来自独立可信认证（mTLS/SPIFFE/…），非 Payload
  parse credential → check signature
  assert not_before <= server_now < not_after
  assert jti not in revocation_store   # 权威源；禁仅靠过期缓存放行
  subject = credential.subject_worker_id
  assert runtime_identity.verified
  assert subject == runtime_identity.worker_id
  assert credential.bound_runtime_id matches runtime_identity  # 若字段存在
  return WorkerAuthContext(
    credential_subject_worker_id=subject,
    authenticated_runtime_identity=runtime_identity,
    worker_id=subject,   # 仅当三元等式成立后
    tenant_id, project_ids, capabilities, jti, not_after)
```

三元等式与门禁见 ACL 表 §1–§2。伪造他者身份 / 过期 / 撤销 → **DENY**（ACL-01/02，L-L-24）。

### 8.4 Worker ID 绑定

- 必须：`credential_subject_worker_id == authenticated_runtime_identity.worker_id == auth.worker_id`。  
- Queue Payload **不得**覆盖身份或授权字段。

### 8.5 有效期与撤销

| 机制 | V1 |
| --- | --- |
| TTL | 默认 ≤ 24h；`not_after` 硬截止 |
| 续发 | 控制面重新签发；旧 jti 可保留至过期 |
| 撤销 | `revocation_store`（DB 表）按 jti；敏感操作锁内或同请求路径检查 |
| 时钟 | 与 Lease 相同：验证时用锁内/请求路径服务端 `utc_now`（见 §3） |

### 8.6 范围授权（钉死）

**权威决策表：** [`B3_1B_ACL_DECISION_TABLE.md`](./B3_1B_ACL_DECISION_TABLE.md)（C1 条件 #3 · B.1/B.2/B.3 修订）。

以该表为准：

- `may_operate_*_view(..., for_mutate=)`；mutate 统一 `execution_mutate_forbidden`  
- Execution 状态：`KNOWN`/`ACTIVE`/`MUTATE_DENY`（含 `TIMED_OUT`；无 `STOPPED`）  
- 敏感写：同事务 view + CAS；authorize 参数为权威 View，禁止 raw row  
- `assignment_id` 方案 B；Capability / ACL-11a/11b  

默认拒绝；scanner 无 reclaim；scheduler 无 Tool；worker 默认无 reclaim。

### 8.7 敏感操作校验时机

| 操作 | 校验 |
| --- | --- |
| claim / renew / resume | 请求入口 verify + 事务内 authorize_same_execution |
| fence / takeover_reclaim / install | verify + authorize_takeover |
| acquire_permit | verify + authorize + !lease_expired |
| submit_docker_op | verify + reclaim/claim creds + authorize |

LeaseProof **不**代替 Credential。

### 8.8 威胁模型边界

控制面与 Credential 签发服务可信；Worker 主机若被完全攻破可盗用未撤销凭证直至 TTL/撤销——V1 接受并依赖短 TTL + 撤销列表；**不**接受 payload 自报身份。
---

## 9. 与现有组件关系

| 组件 | 关系 |
| --- | --- |
| `claim_attempt` | PENDING；写 claim_* + lease_until（锁内 now） |
| `resume_attempt` | §6.3；过期强制 Renew |
| `takeover_attempt` | 授权 + proof + `fence_for_reclaim` |
| interrupt / kill / start / remove | **仅** Docker Operation Broker |
| `install_new_claim_owner` | Reclaim Spec §8 + typed StopEvidence |
| `acquire_permit` | §6.2 强制 !expired |
| Credential | §8 契约 |
| B1/B2/B4 | 不改验收语义 |

`route_ownership`：见 Reclaim Spec §10（已删除 `is_designated_reclaimer`）。

---

## 10. Migration 预告（本轮 0）

```text
-- claim
claim_epoch, claim_token_hash, claim_heartbeat_at, claim_lease_until
-- reclaim (see Reclaim Spec)
reclaim_operation_id, reclaim_owner, reclaim_epoch, reclaim_token_hash,
reclaim_lease_until, reclaim_heartbeat_at,
stop_confirmed_at, stop_confirmed_container_id
```

---

## 11. 测试

L-L-01…**27**：见 Matrix。全部 **NOT_RUN**。

---

## 12. C1 缺口处理

| ID | 本轮 |
| --- | --- |
| G1–G4 / G7–G11 / G15 | 保持二次修订关闭 |
| **GAP-L2** | Docker Operation Broker |
| **GAP-L3** | §8 Credential 契约 |
| **GAP-L4** | Reclaim Spec 停止证据类型 |

---

## 13. 声明

- 产品代码 **0** · Migration **0** · Docker Live **未执行** · 测试 **NOT_RUN**  
- 冻结 Known Limitations：**未修改**  
- 状态：`C1_READY_FOR_REVIEW_ROUND3`  
- **不授权**产品编码 / takeover 合入；交 Agent B 定向复审  
