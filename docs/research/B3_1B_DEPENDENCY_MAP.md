# B3.1b — 依赖与调用关系（C1 Round3）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 状态：`C1_ACL_DECISION_READY_FOR_REVIEW`（C1 上下文：`C1_CONDITIONAL`）  
> 配套：Lease · Reclaim · Broker · [`B3_1B_ACL_DECISION_TABLE.md`](./B3_1B_ACL_DECISION_TABLE.md)

---

## 1. 调用链

```text
Worker (Credential)
  → verify_worker_credential
  → route_ownership
       ├ claim / resume / renew_worker_lease
       ├ fence_for_reclaim
       ├ continue_reclaim → submit_docker_op ──┐
       ├ takeover_reclaim_operation (cancel dop)┤
       └ install_new_claim_owner               │
                                               ▼
                                    Docker Operation Broker
                                       └ Engine API only here
  → acquire_permit_and_open_tool → submit exec op → Broker
  → recover_container / Baseline / arm
```

**禁止：** Worker 持 Docker socket 直接 interrupt/kill/start/remove。

---

## 2. ER（增补）

```text
execution_attempts
  claim_* / reclaim_* / stop_evidence_type / stop_evidence_dop_id
  docker_side_effect_uncertain
       │ 1:*
       ▼
docker_operations (dop_*)
  attempt_id, reclaim_operation_id, reclaim_epoch,
  op_kind, status, cancel_requested, fence_token_hash
```

---

## 3. 函数

| 符号 | 文档 |
| --- | --- |
| `verify_worker_credential` | Lease §8 |
| `may_operate_*_view(..., for_mutate)` / `authorize_*` | ACL 表：View 入参；mutate → `execution_mutate_forbidden`；只读 `attempt.read` 例外 |
| `KNOWN_EXECUTION_STATUSES` / `EXECUTION_MUTATE_DENY_STATUS` | ACL §3.2（含 `TIMED_OUT`；无 `STOPPED`） |
| `submit_docker_op` / `broker_run_loop` / `broker_wait_drain` | Broker Spec（待实现） |
| `persist_stop_evidence` | Reclaim §7 |
| `install_new_claim_owner` | Reclaim §8 |

---

## 4. 失败要点

| 失败 | 动作 |
| --- | --- |
| 旧 reclaim epoch 提交 dop | DENY |
| takeover 后未 drain | 禁 install |
| side_effect_uncertain | 隔离 |
| 伪造/过期/撤销 Credential | DENY |
| 空 container_id 伪称已停 | DENY（须 ABSENT_CONFIRMED） |
| UNKNOWN discovery 当 ABSENT | DENY |

---

## 5. 声明

产品代码 / Migration / Live Docker = 0；状态 `C1_ACL_DECISION_READY_FOR_REVIEW`。
