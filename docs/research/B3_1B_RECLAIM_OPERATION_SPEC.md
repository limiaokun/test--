# B3.1b — Reclaim Operation 规格（C1 Round3：G7–G9 + L2/L4）

> 角色：Agent A（Architecture Author）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 本版状态：`C1_READY_FOR_REVIEW_ROUND3`  
> **本轮：** 产品代码 0 · Migration 0 · Docker Live 未执行 · 测试 NOT_RUN  
> 配套：[`B3_1B_WORKER_LEASE_SPEC.md`](./B3_1B_WORKER_LEASE_SPEC.md) · [`B3_1B_DOCKER_OPERATION_BROKER.md`](./B3_1B_DOCKER_OPERATION_BROKER.md) · [`B3_1B_IMPLEMENTATION_PLAN.md`](./B3_1B_IMPLEMENTATION_PLAN.md)

**硬原则：**

1. Fence 胜者是**唯一**合法 Reclaimer，身份必须持久化。  
2. 安装新 Worker Owner 的 CAS **必须**绑定当前 Reclaim Operation。  
3. 旧 `claim_owner` 在 `RECLAIMING` 下**不是** Reclaimer；仅允许 drain/观察。  
4. **禁止**未定义的 `is_designated_reclaimer()`。  
5. **禁止** Reclaimer 直接调 Docker；突变经 Broker，绑定 `reclaim_operation_id`+`reclaim_epoch`（GAP-L2）。  
6. 停止证据必须分类型；**禁止** `bound_container_id IS NULL` 宽松等同「已停」（GAP-L4）。

---

## 1. 概念分离

| 身份 | 凭证 | 权限 |
| --- | --- | --- |
| Worker Claim Owner | `claim_token` / `claim_epoch` | RUNNING 发 Tool；过期可自救 Renew（见 Lease Spec） |
| Reclaim Operator | `reclaim_token` / `reclaim_epoch` | interrupt、确认停止、安装新 Claim Owner |
| 观察者 / 旧 Claim Owner | 无 reclaim_token | 只读状态 / Job drain；**不得** interrupt 完成安装 |

`claim_*` 与 `reclaim_*` **不得**混用同一 token 字段。

---

## 2. 持久化字段（`execution_attempts`）

编码阶段 Migration；本轮不实施。

| 字段 | 类型 | 空值语义 | 写入 | 约束 |
| --- | --- | --- | --- | --- |
| `reclaim_operation_id` | `TEXT` | `NULL` = 无进行中的 Reclaim Op | 首次 fence 写入 `rop_{hex}` | 非空当 `status=RECLAIMING` |
| `reclaim_owner` | `TEXT` | `NULL` = 无合法 Reclaimer | fence / reclaim-takeover 安装 | **≠** 自动等于 `claim_owner` |
| `reclaim_epoch` | `INTEGER NOT NULL DEFAULT 0` | `0` = 无 Op | 首次 fence → `1`；Reclaimer 接管 → `+1` | 与 `claim_epoch` / `attempt_generation` 独立 |
| `reclaim_token_hash` | `TEXT` | `NULL` = 无有效 Reclaimer 凭证 | fence/接管时写入；清 Op 时 NULL | 明文仅内存 |
| `reclaim_lease_until` | `TEXT` ISO UTC | `NULL` = Reclaimer 租约无效（可被接管） | fence/renew/接管由服务端写入 | 过期权威（同 Lease 时钟规则） |
| `reclaim_heartbeat_at` | `TEXT` ISO UTC | `NULL` = 从未心跳 | Reclaimer renew | 非过期权威 |
| `stop_evidence_type` | `TEXT` | `NULL` = 无有效停止证据 | 见 §7 | 枚举见 GAP-L4 |
| `stop_confirmed_at` | `TEXT` ISO UTC | `NULL` = 未确认 | Broker 票据提交时 | 与 type 同时非空 |
| `stop_confirmed_container_id` | `TEXT` | 按 type | 见 §7 | 不得用「空 id」伪装 ABSENT |
| `stop_evidence_name` | `TEXT` | 可选 | Name 路径 | 确定性 `b3-{att}-g{gen}` |
| `stop_evidence_dop_id` | `TEXT` | 必填当有证据 | 产出该证据的 Broker op | 安装时校验 |
| `docker_side_effect_uncertain` | `INTEGER` 0/1 | 0 默认 | Broker drain 失败时置 1 | =1 禁 install |
| `reclaim_reason` | `TEXT` | 可选 | fence 时 | 审计 |

成功安装新 Claim Owner 并离开 RECLAIMING 后：**清空**全部 `reclaim_*` 与 stop 证据字段（V1 清空）。

---

## 3. 首次 Fence（获得第一次 Reclaim 权限）

### 3.1 谁获得

通过 Lease Spec `takeover_attempt` **fence 事务胜出**的 Worker（已通过：身份认证、范围授权、`LeaseProof`、服务端 Lease 过期判定）。  
该 Worker 成为 `reclaim_owner`，**不是**因为曾是 `claim_owner`。

### 3.2 原子 Fence 事务

```text
fn fence_for_reclaim(db, *, auth: WorkerAuthContext, attempt_id, generation,
                     proof: LeaseProof) -> Result[ReclaimCreds]:
  BEGIN IMMEDIATE
    server_now = read_authority_clock(conn)   # 锁内单次；见 Lease Spec §3
    now_iso = iso_utc(server_now)
    attempt_view = load_attempt_authorized_view(conn, attempt_id)
    assert attempt_view is not None else DENY("not_found")
    assert attempt_view.attempt_generation == generation else DENY("gen_mismatch")
    assert authorize_takeover(auth, attempt_view) else DENY("forbidden")
    assert auth.worker_id == auth.authenticated_worker_id else DENY("spoof")
    row = attempt_view.raw_attempt_row_for_cas()  # 同事务视图；禁止二次按 ID 加载
    assert row.status IN ('CLAIMED','PROVISIONING','RUNNING') else DENY
    assert validate_lease_proof(row, proof) else DENY("bad_proof")
    assert is_claim_lease_expired(row, now_iso) else DENY("lease_not_expired")
    assert auth.worker_id != row.claim_owner else DENY("owner_use_renew")

    rop_id = new_id("rop")
    reclaim_token = secure_random()
    ttl = RECLAIM_LEASE_TTL_SECONDS  # V1 默认 120

    UPDATE execution_attempts SET
      claim_token_hash = NULL,              -- 旧 Claim 凭证立即失效
      tools_armed = 0,
      status = 'RECLAIMING',
      reclaim_operation_id = rop_id,
      reclaim_owner = auth.worker_id,
      reclaim_epoch = 1,
      reclaim_token_hash = sha256(reclaim_token),
      reclaim_lease_until = iso_utc(server_now + ttl),
      reclaim_heartbeat_at = now_iso,
      reclaim_reason = 'lease_takeover',
      stop_confirmed_at = NULL,
      stop_confirmed_container_id = NULL,
      updated_at = now_iso
    WHERE id=? AND attempt_generation=? AND claim_epoch=?
      AND status IN ('CLAIMED','PROVISIONING','RUNNING')
      AND (claim_lease_until IS NULL OR claim_lease_until < ?)
      AND reclaim_operation_id IS NULL

    assert rowcount=1 else DENY("cas_lost")  -- 两 Reclaimer 同时 fence：仅一胜
  COMMIT
  return OK(rop_id, reclaim_epoch=1, reclaim_token)  # 明文仅内存
```

**效果：**

- 旧 `claim_token` 失效 → Permit DENY。  
- `claim_owner` 列可暂留旧值（审计）；**权限上**旧 Owner 不再是 Reclaimer。  
- 仅 fence 胜者持有 `reclaim_token`。

---

## 4. Reclaimer 心跳

```text
fn renew_reclaim_lease(db, *, auth, attempt_id, reclaim_operation_id,
                       reclaim_epoch, reclaim_token, requested_ttl=None):
  BEGIN IMMEDIATE
    server_now = read_authority_clock(conn)
    attempt_view = load_attempt_authorized_view(conn, attempt_id)
    assert attempt_view is not None else DENY("not_found")
    assert authorize_reclaim_continue(auth, attempt_view)  # for_mutate；终态 DENY
    row = attempt_view.raw_attempt_row_for_cas()
    assert row.status == 'RECLAIMING'
    assert row.reclaim_operation_id == reclaim_operation_id
    assert row.reclaim_owner == auth.worker_id
    assert row.reclaim_epoch == reclaim_epoch
    assert const_eq(row.reclaim_token_hash, sha256(reclaim_token))
    # 允许未过期续租；过期则 DENY（须 reclaim_takeover）
    assert row.reclaim_lease_until is not NULL
       and row.reclaim_lease_until >= iso_utc(server_now) else DENY("reclaim_expired")

    UPDATE … SET
      reclaim_lease_until = iso_utc(server_now + clamp(ttl)),
      reclaim_heartbeat_at = iso_utc(server_now)
    WHERE id=? AND reclaim_operation_id=? AND reclaim_epoch=?
      AND reclaim_token_hash=? AND status='RECLAIMING'
    assert rowcount=1 else DENY
  COMMIT
```

---

## 5. Reclaimer 失效与接管（崩溃恢复）

### 5.1 场景

```text
Worker B fence 成功 → interrupt → container confirmed stopped
→ B 在 install_new_claim_owner 前崩溃
→ Worker C 恢复
```

C **不得**仅因 `status=RECLAIMING` 获得安装权。

### 5.2 判定 B 失效

服务端（锁内）：`reclaim_lease_until IS NULL OR reclaim_lease_until < server_now`。

### 5.3 `takeover_reclaim_operation`（新 Reclaimer CAS）

```text
fn takeover_reclaim_operation(db, *, auth, attempt_id, generation,
                              observed_rop_id, observed_reclaim_epoch,
                              observed_reclaim_lease_until):
  BEGIN IMMEDIATE
    server_now = read_authority_clock(conn)
    now_iso = iso_utc(server_now)
    attempt_view = load_attempt_authorized_view(conn, attempt_id)
    assert attempt_view is not None else DENY("not_found")
    assert authorize_takeover(auth, attempt_view)
    row = attempt_view.raw_attempt_row_for_cas()
    assert row.status == 'RECLAIMING'
    assert row.reclaim_operation_id == observed_rop_id
    assert row.reclaim_epoch == observed_reclaim_epoch
    assert row.reclaim_lease_until == observed_reclaim_lease_until  # 快照
    assert is_reclaim_lease_expired(row, now_iso) else DENY("reclaimer_alive")
    assert auth.worker_id != row.reclaim_owner else DENY("use_renew_reclaim")

    new_token = secure_random()
    # 注意：保持同一 reclaim_operation_id（同一次业务 Reclaim）
    # 递增 reclaim_epoch；轮换 token；旧 Reclaimer 凭证立即失效
    UPDATE execution_attempts SET
      reclaim_owner = auth.worker_id,
      reclaim_epoch = reclaim_epoch + 1,
      reclaim_token_hash = sha256(new_token),
      reclaim_lease_until = iso_utc(server_now + RECLAIM_LEASE_TTL),
      reclaim_heartbeat_at = now_iso,
      updated_at = now_iso
      -- stop_confirmed_* 保留：可安全复用（见 §5.4）
    WHERE id=? AND attempt_generation=?
      AND reclaim_operation_id=? AND reclaim_epoch=?
      AND status='RECLAIMING'
      AND (reclaim_lease_until IS NULL OR reclaim_lease_until < ?)
    assert rowcount=1 else DENY("cas_lost")
  COMMIT
  return OK(same_rop_id, new_epoch, new_token)
```

两 Reclaimer 并发接管：同一 `reclaim_epoch` 上 CAS 仅一胜（L-L-20）。

### 5.4 接管时取消 Docker 操作

`takeover_reclaim_operation` 在递增 `reclaim_epoch` 的同一事务内：对该 Attempt 上旧 epoch 的 `docker_operations` 置 `cancel_requested=1`。  
COMMIT 后 `broker_wait_drain`；未排空或 `docker_side_effect_uncertain=1` → **禁止** install（见 Broker Spec）。

### 5.5 confirmed-stop 证据复用

仅当 `stop_evidence_type` 与绑定字段完整，且新 Reclaimer 通过 Broker **再提交**一次同类型验证 op 并成功；失败则清空证据并重跑 interrupt。

---

## 6. 继续 Reclaim（合法 Reclaimer）— 无直接 Docker

```text
fn continue_reclaim(...):
  BEGIN IMMEDIATE
    … 校验 reclaim_owner/epoch/token/lease …
  COMMIT
  # 不得在此直接 docker.* 
  dop = submit_docker_op(INTERRUPT|KILL|STOP, reclaim_creds, target)
  wait broker terminal(dop)
  if FENCED_ABORTED or uncertain: FAIL_CLOSED
  return OK
```

**旧 `claim_owner`：** 无 `reclaim_token` → **DENY**。  
迟到调用：epoch 已变 → `submit_docker_op` **DENY**（L-L-21/22）。

---

## 7. 停止证据类型（GAP-L4）

**禁止**用「`container_id` 为空」表示已停止。

| `stop_evidence_type` | 含义 | 必填字段 | 归属校验 |
| --- | --- | --- | --- |
| `BOUND_STOPPED` | 已绑定 id 确认 exited/dead | `stop_confirmed_container_id = bound_container_id`（非空） | labels `b3.attempt_id`/`generation` 匹配；Broker dop 成功 |
| `DISCOVERED_STOPPED` | 未绑定但 Name/Labels 发现唯一容器并确认停 | `stop_confirmed_container_id` 非空；`stop_evidence_name`；labels | Name=`b3-{att}-g{gen}`；唯一候选；与 attempt/gen 一致 |
| `ABSENT_CONFIRMED` | 成功查询确认**不存在**匹配容器 | `stop_confirmed_container_id` 必须为 **NULL**；`stop_evidence_type=ABSENT_CONFIRMED` | Broker 返回 NOT_FOUND（非 UNKNOWN）；记录 dop_id |

```text
fn persist_stop_evidence(db, *, auth, reclaim_creds, evidence: StopEvidence, dop_id):
  BEGIN IMMEDIATE
    server_now = utc_now()
    assert current_reclaimer_valid(...)
    assert docker_op(dop_id) SUCCEEDED
       and op.reclaim_epoch == row.reclaim_epoch
       and op.attempt_id == row.id
    match evidence.type:
      BOUND_STOPPED:
        assert row.bound_container_id is not NULL
        assert evidence.container_id == row.bound_container_id
      DISCOVERED_STOPPED:
        assert row.bound_container_id is NULL
        assert evidence.container_id is not NULL
        assert evidence.name == expected_deterministic_name(row)
      ABSENT_CONFIRMED:
        assert evidence.container_id is NULL
        assert evidence.discovery == NOT_FOUND  # 非 UNKNOWN
      else: DENY
    UPDATE … SET
      stop_evidence_type=?,
      stop_confirmed_at=now_iso,
      stop_confirmed_container_id=evidence.container_id,  # ABSENT 则为 NULL
      stop_evidence_name=?,
      stop_evidence_dop_id=dop_id
    WHERE … reclaim CAS …
  COMMIT
```

伪造「空 id = 已停」但 type≠`ABSENT_CONFIRMED` → **DENY**（L-L-26）。  
DISCOVERED 路径必须过归属验证（L-L-27）。

---

## 8. 安装新 Claim Owner

```text
fn install_new_claim_owner(..., expected_evidence_type, expected_container_id|None,
                           expected_dop_id):
  BEGIN IMMEDIATE
    server_now = utc_now()
    …
    assert reclaim_* 全匹配且 lease 未过期
    assert row.docker_side_effect_uncertain == 0
    assert no mutation op QUEUED/RUNNING for attempt
    assert row.stop_evidence_type == expected_evidence_type
    assert row.stop_evidence_dop_id == expected_dop_id
    assert row.stop_confirmed_at is not NULL
    match expected_evidence_type:
      BOUND_STOPPED:
        assert expected_container_id == row.bound_container_id
           == row.stop_confirmed_container_id
      DISCOVERED_STOPPED:
        assert row.bound_container_id is NULL
        assert expected_container_id == row.stop_confirmed_container_id  # 非空
      ABSENT_CONFIRMED:
        assert row.stop_confirmed_container_id is NULL
        assert expected_container_id is NULL
    UPDATE … 安装 claim_* … 清空 reclaim_* 与 stop_evidence_* …
    WHERE … AND stop_evidence_type=? AND stop_evidence_dop_id=? …
  COMMIT
```

未知副作用或未排空 Broker → **DENY**；保持隔离。

---

## 9. 完整时序

```text
fence_for_reclaim
→ 保留 Workspace 写保护
→ submit_docker_op(INTERRUPT) → Broker 执行 → drain
→ submit 验证 inspect → persist_stop_evidence(typed)
→ （崩溃）takeover_reclaim：cancel 旧 dop → drain → …
→ install_new_claim_owner（rop + epoch + token + typed evidence + dop）
→ recover / Baseline / arm
```

---

## 10. `route_ownership`

（同前；无 `is_designated_reclaimer`。RECLAIMING 分支仅 `reclaim_creds` 或 `takeover_reclaim_operation`。）

---

## 10. `route_ownership`（删除 is_designated_reclaimer）

```text
fn route_ownership(att, auth, presented_claim_token, proof|None,
                   reclaim_creds|None):
  assert auth.worker_id == auth.authenticated_worker_id
  if att.status == PENDING:
    return claim_attempt(auth, …)
  if att.status in TERMINAL | STOP_FAILED:
    return REJECT
  if att.status == RECLAIMING:
    if reclaim_creds matches att.reclaim_* and not reclaim_lease_expired:
      return continue_reclaim / install_new_claim_owner
    if reclaim_lease_expired and proof_or_observed_reclaim_snapshot:
      return takeover_reclaim_operation(auth, …)
    # 旧 claim_owner 无 reclaim_creds → REJECT（非 Reclaimer）
    return REJECT
  if auth.worker_id == att.claim_owner and claim_token_matches:
    return resume_attempt  # 内部：若 claim lease 过期必须先 renew 成功
  if proof is not None:
    return fence_for_reclaim / takeover_attempt(auth, proof)
  return REJECT
```

---

## 11. 常量（V1）

| 常量 | 默认 |
| --- | --- |
| `RECLAIM_LEASE_TTL_SECONDS` | `120` |
| `RECLAIM_HEARTBEAT_INTERVAL_SECONDS` | `40` |
| `BROKER_DRAIN_TIMEOUT_SECONDS` | `60` |

---

## 12. 声明

- 关闭：C1-G7/G8/G9；本轮增补 **GAP-L2 / L4**（设计）  
- 产品代码 / Migration / Docker：**0 / 0 / 未执行**  
- 状态：`C1_READY_FOR_REVIEW_ROUND3`  
- **不授权** takeover 合入 / 编码   
