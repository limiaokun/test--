# B3.1b — Worker / Execution ACL 决策表（C1 条件 #3 · ACL-R2 补丁）

> 角色：Agent A（Architecture Author）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> C1 上下文：`C1_CONDITIONAL` · 条件 #3：**开放**（本轮**不**自行关闭）  
> 本版状态：`C1_ACL_DECISION_READY_FOR_REVIEW`  
> **本轮：** 仅文档 · 产品代码 0 · Migration 0 · Docker 未执行 · 测试 NOT_RUN  
> 配套：Lease Spec · Security Test Matrix · [`B3_1B_ACL_REVIEW_REPORT_FINAL.md`](./B3_1B_ACL_REVIEW_REPORT_FINAL.md)

**默认：拒绝。** 不批准 takeover 合入；不宣布条件 #3 关闭。

本轮仅修 **ACL-R2-01**（Execution 状态枚举）与 **ACL-R2-02**（终态拒绝统一接线）。B.1 / B.3 / assignment_id 方案 B 保持不回退。

---

## 1. 三元身份与 Credential 门禁（保持）

与前版相同：`credential_subject_worker_id == authenticated_runtime_identity.worker_id == auth.worker_id`；C1–C5；运行时身份独立验证。详见前节契约（未回退）。

---

## 2. Schema 核对 @86164a0（B.2 事实）

| 资源 | 基线表 | 与「禁用」相关的实际列 | V1 ACL 规则 |
| --- | --- | --- | --- |
| Tenant | `tenants` | **无** `disabled` | **V1 不检查** disabled（字段不存在） |
| Project | `projects` | `archived INTEGER NOT NULL DEFAULT 0` | `archived ≠ 0` → **DENY**（作为不可用） |
| Assignment | `orchestration_assignments` | **无** disabled；有 `status TEXT` | **V1 不检查** disabled；见 §3.3 |
| Execution | `agent_executions` | **无** disabled；有 `status TEXT`；**无** `project_id` 列 | 无 disabled 字段；状态见 §3.3；project 经链解析 |
| Attempt | `execution_attempts` | `status`；`execution_id` NOT NULL | 链经 `execution_id` |
| Agent Instance | `agent_instances` | `project_id` **可空** | 用于 assignment_id NULL 时解析 project |

**禁止**在文档中假装已检查不存在的 `Tenant.disabled` / `Assignment.disabled` / `Execution.disabled`。  
**禁止**本轮为 ACL 文档新增 Migration。

### 2.1 `assignment_id` 决定：**方案 B — 允许 NULL**

基线：`agent_executions.assignment_id TEXT REFERENCES … ON DELETE SET NULL` → **可空**。

| 项 | 规则 |
| --- | --- |
| 合法 NULL 来源 | （1）非编排直连 Agent Execution；（2）Assignment 删除后 SET NULL |
| NULL 时 Project 来源 | `agent_instances.project_id`（经 `execution.agent_instance_id`）；**若为 NULL → DENY** |
| NULL 时 Tenant | `execution.tenant_id` 必须存在，且等于解析出的 Project.`tenant_id` |
| 非 NULL 时 | Assignment 行必须存在；`assignment.tenant_id == execution.tenant_id`；Project 优先取自 `orchestration_runs.project_id`（经 `assignment.run_id`），并与 Instance/链一致 |
| 不得因缺 Assignment | **跳过** Tenant/Project 校验 |

---

## 3. 权威视图加载与归属（B.2 规则写入加载器）

### 3.1 解析 Project（统一）

```text
fn resolve_project_for_execution(exe) -> Project | None:
  if exe.assignment_id is not None:
    asn = db.assignment(exe.assignment_id)
    if asn is None: return None
    if asn.tenant_id != exe.tenant_id: return None
    run = db.orchestration_run(asn.run_id)
    if run is None: return None
    if run.tenant_id != exe.tenant_id: return None
    proj = db.project(run.project_id)
    if proj is None: return None
    # 若 instance 也有 project_id，必须一致
    inst = db.agent_instance(exe.agent_instance_id)
    if inst is None: return None
    if inst.project_id is not None and inst.project_id != proj.id: return None
    return proj
  # assignment_id IS NULL
  inst = db.agent_instance(exe.agent_instance_id)
  if inst is None or inst.project_id is None: return None
  if inst.tenant_id != exe.tenant_id: return None
  return db.project(inst.project_id)
```

### 3.2 可用性与 Execution 状态（ACL-R2-01）

```text
fn project_unavailable(proj) -> bool:
  return proj is None or int(proj.archived) != 0

# V1 不检查：tenants.disabled / assignments.disabled / executions.disabled（列不存在）
```

#### 源码映射（`agent_executions.status` @86164a0）

| 集合 | 完整枚举 | 源码依据 |
| --- | --- | --- |
| **活跃（允许 mutate ACL）** | `QUEUED`, `RUNNING`, `ALLOCATED`, `PROVISIONING` | `[S]` `execution_control.py` L12：`_ACTIVE_EXECUTION` |
| **终态（mutate DENY）** | `SUCCEEDED`, `FAILED`, `CANCELLED`, `TIMED_OUT` | `[S]` `store.py` L2098：`finished = status in {…}`；`execution_control.py` L163 同集；L168 写入 `TIMED_OUT` |
| **默认创建** | `QUEUED` | `[S]` `db.py` `agent_executions.status … DEFAULT 'QUEUED'`；`runtime_adapter` / `assignment_scheduler` 创建 `QUEUED` |
| **显式写入的其他活跃** | `RUNNING` | `[S]` `execution_runner.py` / `assignment_scheduler` → `RUNNING` |
| **不采用** | `STOPPED` | **基线无** `agent_executions.status='STOPPED'` 赋值/终态判定；**删除**出 ACL 枚举 |

```text
KNOWN_EXECUTION_STATUSES = frozenset({
  # active
  "QUEUED", "RUNNING", "ALLOCATED", "PROVISIONING",
  # terminal
  "SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT",
})

EXECUTION_ACTIVE_STATUS = frozenset({
  "QUEUED", "RUNNING", "ALLOCATED", "PROVISIONING",
})

EXECUTION_MUTATE_DENY_STATUS = frozenset({
  "SUCCEEDED", "FAILED", "CANCELLED", "TIMED_OUT",
})
# 不变量：KNOWN == ACTIVE ∪ MUTATE_DENY；二者不相交

fn execution_mutate_forbidden(execution_view) -> bool:
  # 入参必须是权威 ExecutionView / AttemptView.as_execution_view()
  st = execution_view.execution_status   # 视图字段名；禁止读未校验 DTO
  if st not in KNOWN_EXECUTION_STATUSES:
    return true    # 未知 → DENY mutate
  return st in EXECUTION_MUTATE_DENY_STATUS
```

| 状态 | 类别 | mutate ACL | 说明 |
| --- | --- | --- | --- |
| QUEUED | 活跃 | 允许（再经 capability/Lease） | 默认/入队 |
| RUNNING | 活跃 | 允许 | 执行中 |
| ALLOCATED | 活跃 | 允许 | 控制面视为 active；即使少见写入仍属已知 |
| PROVISIONING | 活跃 | 允许 | 同上（勿与 Attempt `PROVISIONING` 混淆） |
| SUCCEEDED | 终态 | **DENY** | finished |
| FAILED | 终态 | **DENY** | finished |
| CANCELLED | 终态 | **DENY** | cancel 路径 |
| TIMED_OUT | 终态 | **DENY** | lease 回收 → TIMED_OUT |
| 其他任意字符串 | 未知 | **DENY** | fail-closed |
| STOPPED | — | **不在 KNOWN** | 无基线依据；若出现 → 未知 → DENY |

**只读例外：** `attempt.read` **不**调用 `execution_mutate_forbidden`；仍要求归属链 + Project 未 archived + capability `attempt.read`。  
**不得**把该例外扩大到 claim / tool / reclaim / docker.mutate。

### 3.3 加载 Attempt 权威视图（单次读路径）

```text
fn load_attempt_authorized_view(conn, attempt_id) -> AttemptView | None:
  # conn 必须处于调用方选定的读事务/写事务内（见 §4）
  att = SELECT attempt …
  if att is None: return None
  exe = SELECT execution WHERE id=att.execution_id
  if exe is None: return None
  if att.execution_id != exe.id: return None
  if att.tenant_id != exe.tenant_id: return None   # attempts 亦有 tenant_id
  proj = resolve_project_for_execution(exe)
  if project_unavailable(proj): return None
  if exe.tenant_id != proj.tenant_id: return None
  ten = SELECT tenant WHERE id=proj.tenant_id
  if ten is None: return None
  # Tenant：V1 无 disabled 字段 → 不检查 disabled
  asn = None
  if exe.assignment_id is not None:
    asn = SELECT assignment …
    if asn is None: return None
    if asn.tenant_id != exe.tenant_id: return None
  return AttemptView(
    attempt_id=att.id,
    attempt_generation=att.attempt_generation,
    attempt_status=att.status,
    attempt_row_version=att.updated_at,   # 或专用 version；用于写前复验
    execution_id=exe.id,
    execution_status=exe.status,
    execution_updated_at=exe.updated_at,
    assignment_id=exe.assignment_id,
    project_id=proj.id,
    tenant_id=proj.tenant_id,
    archived=proj.archived,
  )
```

`load_execution_authorized_view` 同理，一次组装 `ExecutionView`（含 project/tenant/assignment 快照字段），**不再**假定 Execution 行上有 `project_id` 列。

---

## 4. 授权一致性快照与写路径（B.1）

### 4.1 视图函数 + 终态接线（ACL-R2-02）

```text
fn may_operate_execution_view(
    auth, exe_view: ExecutionView, *, for_mutate: bool
) -> bool:
  if exe_view is None: return false
  if auth.tenant_id != exe_view.tenant_id: return false
  if exe_view.project_id not in auth.project_ids: return false
  if exe_view.execution_id in auth.denied_execution_ids: return false
  if exe_view.archived: return false
  if for_mutate and execution_mutate_forbidden(exe_view):
    return false   # 终态或未知 status → DENY
  if auth.execution_scope == ALL_IN_PROJECTS: return true
  if auth.execution_scope == ALLOWLIST:
    return exe_view.execution_id in auth.allowed_execution_ids
  return false

fn may_operate_attempt_view(
    auth, attempt_view: AttemptView, *, for_mutate: bool
) -> bool:
  if attempt_view is None: return false
  # 禁止按 ID 重载；for_mutate 透传 → 继承所属 Execution 终态规则
  return may_operate_execution_view(
    auth, attempt_view.as_execution_view(), for_mutate=for_mutate)

fn authorize_same_execution(
    auth, execution_view: ExecutionView, *, for_mutate: bool = true
) -> bool:
  return may_operate_execution_view(
    auth, execution_view, for_mutate=for_mutate)

fn authorize_takeover(auth, attempt_view: AttemptView) -> bool:
  if attempt_view is None: return false
  if not may_operate_attempt_view(auth, attempt_view, for_mutate=true):
    return false
  if not has_capability(auth, "attempt.reclaim"): return false
  return true

fn authorize_reclaim_execute(auth, attempt_view: AttemptView) -> bool:
  if attempt_view is None: return false
  if not may_operate_attempt_view(auth, attempt_view, for_mutate=true):
    return false   # 含终态；不得绕过
  if not has_capability(auth, "attempt.reclaim.execute"): return false
  return true

fn authorize_reclaim_continue(auth, attempt_view: AttemptView) -> bool:
  # renew_reclaim_lease / continue_reclaim：同属 mutate
  if attempt_view is None: return false
  if not may_operate_attempt_view(auth, attempt_view, for_mutate=true):
    return false
  if not has_capability(auth, "attempt.reclaim"): return false
  return true

fn authorize_attempt_read(auth, attempt_view: AttemptView) -> bool:
  if attempt_view is None: return false
  if not may_operate_attempt_view(auth, attempt_view, for_mutate=false):
    return false   # 终态仍可读
  return has_capability(auth, "attempt.read")
```

#### Mutate 授权接线表

| 授权函数 | 终态检查 | 方式 |
| --- | --- | --- |
| `may_operate_execution_view(..., for_mutate=true)` | **是** | 内调 `execution_mutate_forbidden` |
| `may_operate_attempt_view(..., for_mutate=true)` | **是** | 透传 |
| `authorize_same_execution`（默认） | **是** | `for_mutate=true` |
| `authorize_takeover` | **是** | 经 attempt_view mutate |
| `authorize_reclaim_execute` | **是** | 经 attempt_view mutate |
| `authorize_reclaim_continue` | **是** | 经 attempt_view mutate |
| claim/renew/permit/fence/docker 写路径 | **是** | 必须先过上述 mutate authorize |
| `authorize_attempt_read` / `attempt.read` | **否** | `for_mutate=false` 唯一例外 |

**禁止：** 只在 takeover 查终态；**禁止** Attempt 活跃却绕过所属 Execution 终态；**禁止**持 view 后再按 ID 加载。

### 4.2 读判定快照边界

| 场景 | 边界 |
| --- | --- |
| 只读授权检查 | `BEGIN` 读事务（SQLite：共享锁或与写相同连接上的一致性读）内：`load_*_view` + `may_operate_*_view`；提交前视图仅用于该次响应 |
| 与写分离的预检 | 预检结果**不得**单独作为写授权；写路径必须 §4.3 |

数据库读快照 **≠** 自动保证后续写入安全。

### 4.3 敏感写：同事务授权 + CAS（强制）

所有敏感写（claim / renew / fence / takeover_reclaim / install / acquire_permit / submit_docker_op 登记）必须：

```text
BEGIN IMMEDIATE
  server_now = utc_now()                    # 锁内
  view = load_attempt_authorized_view(conn, attempt_id)
  assert authorize_*(auth, view)            # 仅用本事务内 view
  assert capability / lease / reclaim 条件
  # 行级 CAS：绑定加载时快照版本，防止漂移
  UPDATE … SET …
  WHERE id=? AND attempt_generation=?
    AND updated_at=?                        # == view.attempt_row_version
    AND <状态机谓词>
    AND <claim_epoch / reclaim_epoch 等>
  if rowcount != 1: ROLLBACK; DENY("cas_lost_or_state_changed")
COMMIT
```

| 机制 | 作用 |
| --- | --- |
| `BEGIN IMMEDIATE` | 写锁；本操作内单次权威时间 |
| 同事务 `load_*_view` | 授权与写入所见同一库状态 |
| `updated_at`（或 version）CAS | 防止「ACL 通过后、写入前」行被他者修改 |
| Lease/Reclaim epoch CAS | 执行权 fencing（既有 Spec） |

若 UPDATE 因版本不匹配失败 → **DENY**；调用方重新加载，不得沿用旧 view。

---

## 5. Capability 与签发/运行时（B.3）

### 5.1 签发阶段

| 规则 | 行为 |
| --- | --- |
| 非法角色标签（非白名单） | **拒绝签发**（ACL-11b） |
| 合法角色 | 控制面展开为 `capabilities` 并写入 Credential |
| 展开结果 | 每个 capability ∈ `KNOWN_CAPABILITIES`，否则拒签 |
| Credential 内 `roles` | 可选审计标签；**不作为**运行时授权输入 |

### 5.2 运行时

| 规则 | 行为 |
| --- | --- |
| 授权判断 | **只认** `auth.capabilities` |
| 未知 Capability | **DENY**（ACL-11a） |
| 缺失所需 Capability | **DENY**（ACL-11a） |
| 根据 roles 自动扩权 | **禁止** |
| 忽略 Credential.roles | 运行时授权路径不读取 roles |

```text
fn has_capability(auth, cap: str) -> bool:
  if cap not in KNOWN_CAPABILITIES: return false   # ACL-11a
  return cap in auth.capabilities
```

操作×Capability 矩阵（worker/scheduler/reclaim_operator/scanner 默认展开）保持前版 §5.2–5.3，**不回退**到宽角色交集。

---

## 6. 计划测试（全部 NOT_RUN）

| ID | 场景 | 预期 |
| --- | --- | --- |
| ACL-01…10 | （同前） | DENY / 按表 |
| **ACL-11a** | 运行时未知或缺失 Capability | **DENY** |
| **ACL-11b** | 签发阶段非法角色 | **拒绝签发** |
| ACL-12 | ACL 通过但 Claim/Lease 失效 | **DENY** |
| ACL-13 | 持 view 后资源 `updated_at` 变更再写 | CAS **DENY** |
| ACL-14 | `assignment_id` NULL 且 instance.project_id NULL | **DENY** |
| ACL-15 | Project `archived=1` | **DENY** |
| ACL-16 | Execution=`SUCCEEDED`/`FAILED`/`CANCELLED` mutate | **DENY** |
| ACL-17 | Execution=`TIMED_OUT` mutate | **DENY** |
| ACL-18 | Execution 未知 status mutate | **DENY** |
| ACL-19 | Execution∈ACTIVE 合法 mutate（ACL+capability） | 不因终态规则误拒 |
| ACL-20 | Execution 终态 + `attempt.read` | **允许**（只读例外） |
| ACL-21 | `authorize_same_execution` 终态 | **DENY** |
| ACL-22 | `authorize_takeover` / `authorize_reclaim_execute` 终态 | **DENY** |
| ACL-23 | Attempt 非终态但所属 Execution 终态 | mutate **DENY** |

原 ACL-11 废止，拆为 11a/11b。

---

## 7. V1 不检查清单（显式）

| 项 | 原因 |
| --- | --- |
| `tenants.disabled` | 列不存在 @86164a0 |
| `orchestration_assignments.disabled` | 列不存在 |
| `agent_executions.disabled` | 列不存在 |
| Assignment.status 细粒度 ACL | V1 仅要求存在性+tenant 一致；业务调度状态机另管 |
| 为 ACL 新增 Schema/Migration | 本轮禁止 |

---

## 8. 非目标 / 声明

- 产品代码 / Migration / Docker：**0** · 测试：**NOT_RUN**  
- 状态：`C1_ACL_DECISION_READY_FOR_REVIEW`  
- C1 / 条件 #3：**不**自行关闭；交 Agent B 再审  
- **不**启动阶段二 Broker/Credential 编码  
