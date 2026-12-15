# B3.1b — Docker Operation Broker（GAP-L2）

> 角色：Agent A（Architecture Author）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 状态：`C1_READY_FOR_REVIEW_ROUND3`  
> **本轮：** 产品代码 0 · Migration 0 · 真实 Docker **未执行** · 测试 NOT_RUN  
> 配套：[`B3_1B_RECLAIM_OPERATION_SPEC.md`](./B3_1B_RECLAIM_OPERATION_SPEC.md) · [`B3_1B_WORKER_LEASE_SPEC.md`](./B3_1B_WORKER_LEASE_SPEC.md)

**硬原则：**

1. **禁止** Worker / Reclaimer 进程直接调用 Docker Engine API 做 Attempt 容器生命周期操作。  
2. 所有 `interrupt` / `kill` / `start` / `stop` / `remove` / 受控 `inspect-for-mutation` 必须经 **Docker Operation Broker**。  
3. **禁止**仅用「Docker 调用前再查一次 DB」解决 TOCTOU——必须把操作登记进 DB，并以 **epoch fencing + 单飞串行 + 完成确认** 关闭副作用窗口。  
4. 旧 Reclaimer 被接管后，其未完成/迟到操作必须被取消或证明无影响；否则 **禁止** `install_new_claim_owner`。

---

## 1. 谁可执行何种 Docker 操作

| 操作类 | 允许提交者 | 执行者 | 绑定凭证 |
| --- | --- | --- | --- |
| create / start（Provision） | 当前 **Claim Owner**（有效 claim token + lease） | Broker | `claim_epoch` + `attempt_id` |
| docker exec（Tool） | Claim Owner via Permit | Broker（或 Tool 通道同等 fencing） | claim + tool_op_id |
| interrupt / kill / stop | 当前 **Reclaim Owner** | Broker | `reclaim_operation_id` + `reclaim_epoch` |
| remove（清理） | Reclaim Owner 或平台 cleanup 角色 | Broker | rop 或 cleanup ticket |
| 只读 inspect（观测） | Claim/Reclaim/只读运维 | Broker 或只读旁路 | 不得产生突变；观测结果不可单独作 install 证据除非经 §StopEvidence |

Worker **不得**持有可对任意容器发令的裸 Docker 套接字权限（V1 威胁模型：Broker 为唯一持有 Engine 客户端的控制面组件）。

---

## 2. 数据模型（计划表 `docker_operations`）

本轮不实施 Migration；字段规格如下。

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `id` | TEXT PK | `dop_{hex}` |
| `attempt_id` | TEXT | 目标 Attempt |
| `attempt_generation` | INTEGER | 业务世代 |
| `reclaim_operation_id` | TEXT NULL | Reclaim 路径必填 |
| `reclaim_epoch` | INTEGER NULL | 提交时的 reclaim epoch |
| `claim_epoch` | INTEGER NULL | Provision/Tool 路径 |
| `op_kind` | TEXT | `INTERRUPT`/`KILL`/`STOP`/`START`/`REMOVE`/`CREATE`/… |
| `target_ref` | TEXT | container_id 或确定性 Name |
| `target_labels_json` | TEXT | 期望 labels（attempt/gen） |
| `status` | TEXT | `QUEUED`→`RUNNING`→`SUCCEEDED`/`FAILED`/`CANCELLED`/`FENCED_ABORTED` |
| `submitted_by` | TEXT | worker_id |
| `fence_token_hash` | TEXT | 提交时 claim 或 reclaim token hash 快照 |
| `cancel_requested` | INTEGER | 1=要求取消 |
| `engine_action_id` | TEXT NULL | Engine 侧关联（若有） |
| `started_at` / `finished_at` | TEXT | 锁内时钟 |
| `result_code` / `result_detail` | TEXT | 审计；禁含 token |

**唯一串行约束（V1）：**  
`UNIQUE` 部分索引或 CAS：同一 `attempt_id` 上至多一个 `status IN ('QUEUED','RUNNING')` 的**突变**操作（create/start/stop/kill/interrupt/remove）。

---

## 3. 提交与执行（反 TOCTOU）

### 3.1 禁止模式

```text
# 禁止
check DB reclaim_epoch == my_epoch
→ docker.kill(...)          # 窗口内 epoch 已变
```

### 3.2 强制模式

```text
fn submit_docker_op(db, *, auth, attempt_id, reclaim_creds|claim_creds, op_kind, target):
  BEGIN IMMEDIATE
    server_now = utc_now()
    row = SELECT attempt …
    assert auth 有效且范围授权
    if op_kind in RECLAIM_MUTATIONS:
      assert row.status == 'RECLAIMING'
      assert row.reclaim_operation_id == creds.rop_id
      assert row.reclaim_owner == auth.worker_id
      assert row.reclaim_epoch == creds.reclaim_epoch
      assert const_eq(row.reclaim_token_hash, sha256(creds.token))
      assert not reclaim_lease_expired(row, now)
      assert no_inflight_mutation(attempt_id) else DENY("busy")
    …
    INSERT docker_operations(
      id=dop_*, status='QUEUED',
      reclaim_operation_id, reclaim_epoch, fence_token_hash=row.reclaim_token_hash,
      …)
  COMMIT
  return dop_id
  # Worker 不直接调 Docker；仅拿到 dop_id
```

```text
fn broker_run_loop():
  BEGIN IMMEDIATE
    pick QUEUED op FOR UPDATE / CAS → status='RUNNING'
    snap = (attempt_id, reclaim_operation_id, reclaim_epoch, fence_token_hash, target)
  COMMIT

  # Engine 调用仅在 Broker 内；仍受取消轮询约束
  while acting:
    if cancel_requested or epoch_fenced(snap): abort Engine 尽力取消；标 FENCED_ABORTED
    else progress Docker API

  BEGIN IMMEDIATE
    # 完成登记前再次验证 epoch/token_hash 仍匹配当前 Attempt 行
    if not still_authorized(snap):
      status = FENCED_ABORTED   # 即使 Engine 已部分执行
      # 若无法证明无副作用 → 置 Attempt 隔离标志 docker_side_effect_uncertain=1
    else:
      status = SUCCEEDED|FAILED
  COMMIT
```

**要点：** 授权证据在 **INSERT QUEUED** 与 **完成登记** 两次锁内校验；Engine 调用夹在中间，但：

1. 同 Attempt 突变操作**单飞**；  
2. `takeover_reclaim_operation` / 安装新 Owner **必须**先 `cancel_and_drain` 该 Attempt 上所有 QUEUED/RUNNING op；  
3. 旧 epoch 的 RUNNING op 被标 `FENCED_ABORTED`；若 drain 超时或副作用不确定 → **禁止 install**，进隔离 / `STOP_FAILED`。

---

## 4. Reclaim 接管与迟到操作（L-L-21…23）

```text
fn takeover_reclaim_operation(...):
  BEGIN IMMEDIATE
    … 校验 reclaim lease 过期 …
    UPDATE reclaim_epoch+=1, 新 reclaim_token_hash, …
    UPDATE docker_operations SET cancel_requested=1
      WHERE attempt_id=? AND reclaim_operation_id=?
        AND reclaim_epoch=?   -- 旧 epoch
        AND status IN ('QUEUED','RUNNING')
  COMMIT

  broker_wait_drain(attempt_id, timeout)
  if any still RUNNING or side_effect_uncertain:
    return FAIL_CLOSED  # 不得 install_new_claim_owner
```

| 场景 | 预期 |
| --- | --- |
| 旧 Reclaimer 事务后暂停，lease 被接管，再调 Docker | **无法**直接调 Engine；`submit_docker_op` 因 epoch/token **DENY**；若已有 RUNNING op → 被 cancel/FENCED_ABORTED |
| 新 Owner 安装后旧 Reclaimer interrupt | submit DENY（非 RECLAIMING 或 epoch 不匹配）；Broker 拒执行 |
| Broker 执行中 reclaim 被接管 | cancel_requested；完成后 FENCED_ABORTED；未 drain 前禁 install |

---

## 5. 与停止证据、安装门禁

- `persist_stop_confirmed` **仅**接受 Broker 产出的、绑定 `dop_id` + 当前 `reclaim_epoch` 的 inspect 结果票据。  
- `install_new_claim_owner` 额外断言：  
  - 无 `QUEUED`/`RUNNING` mutation op；  
  - 无 `docker_side_effect_uncertain`；  
  - StopEvidence 有效（见 Reclaim Spec GAP-L4）。

---

## 6. V1 部署形态

| 项 | V1 |
| --- | --- |
| Broker 进程 | 与 PlatformDB 同控制面主机（可同进程内线程/队列，逻辑上仍是 Broker） |
| Engine 访问 | 仅 Broker 持有 Docker socket / API 凭证 |
| Worker | 仅 DB API + 提交 dop；无套接字 |

---

## 7. 声明

- 关闭目标：GAP-L2（设计）  
- 产品代码 / Migration / Live Docker：**0**  
- 状态：`C1_READY_FOR_REVIEW_ROUND3`  
- **不授权**编码或 takeover 合入  
