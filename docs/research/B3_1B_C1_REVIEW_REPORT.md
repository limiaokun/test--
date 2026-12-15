# B3.1b Worker Lease — C1 专项独立复审报告

> 角色：Agent B（Independent QA / Architecture Reviewer）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> Round3：CONDITIONAL APPROVAL · 条件 C1 / GAP-L1  
> 本轮输入：`C1_READY_FOR_REVIEW`  
> 审查对象：`B3_1B_WORKER_LEASE_SPEC.md` · Plan · Dependency Map · Test Matrix  
> **本轮：** 未改产品代码 · Migration · 冻结 Known Limitations

### 审查环境

| 项 | 值 |
| --- | --- |
| 源码对照 Worktree | `%TEMP%\b3-1b-c1-86164a0` @ `86164a0`（干净） |
| 规格文档 | 主工作区修订稿（相对基线提交未入库） |
| 时钟基线 | `[S]` `issue_fix_bot.timeutil.utc_now` = `datetime.now(UTC)`（进程壁钟，非 SQLite `datetime('now')`） |

证据：`[D]` 规格/计划 · `[S]` 基线源码 · `[P]` 计划测试 NOT_RUN · `[U]` 未验证

---

## 总体意见

**C1_REJECTED — GAP-L1 / C1 未关闭；不得据此合入 takeover 路径。**

规格相对 Round3 条件清单有明显进步（字段、`LeaseProof` 快照语义、过期≠执行权、Renew↔Takeover CAS 竞争、token 改存 hash）。但对照任务书强制项，仍存在**未控制的关键歧义**：

1. **Reclaimer 身份未持久化**；`is_designated_reclaimer(...)` 未定义；安装新 Owner 的 CAS **不绑定** fence 胜者 → 他方进程可在 RECLAIMING 后抢装新 Owner（越权获得新 token）。  
2. **权威时间在 `BEGIN IMMEDIATE` 之外读取**；安装事务再次调用 `utc_now()`；时钟回拨「护栏」无具体算法。  
3. **Permit 与过期关系在 Spec/Plan 间不一致**（「可选加固」vs §3.5 完全不检 `claim_lease_until`）。

不得因 Agent A 将 L1 标为「关闭（设计）」而视为 C1 通过。

---

## C1-R1：权威时间与事务边界 — **High / 阻断（条件性）**

### 依据

| 位置 | 内容 |
| --- | --- |
| Lease Spec §4.2 | `server_now = utc_now()` **在** `BEGIN IMMEDIATE` **之前** |
| Lease Spec §5.6 | takeover 同样先 `server_now = utc_now()` 再开事务；安装段再次 `utc_now()+TTL` |
| Lease Spec §3.1 | 声称服务端权威、回拨超护栏 fail-closed |
| `[S]` `timeutil.utc_now` | 进程 UTC 壁钟；无回拨检测 |

### 判定

| 检查项 | 结果 |
| --- | --- |
| `server_now` 在写锁之后取得 | **否** |
| 同一逻辑操作仅一个权威时间值 | **否**（renew 外取；install 再取） |
| 多进程统一可信时钟 | 单机同 NTP 下可接受；**未**用 DB 单调时间；跨主机未定义 |
| 时钟回拨检测具体定义 | **无**（「平台护栏」空） |
| 时间不可用 fail-closed | 有意图；实现依赖 `utc_now` 抛错（壁钟几乎不抛） |

### 事务外取时的具体影响

- **安全性（接管准入）：** CAS 仍带 `claim_lease_until < ?`（同一陈旧 `now_iso`）。若等待锁期间 Owner 成功 Renew，则 `until` 被拉长，Takeover **DENY** — 偏向 fail-closed，不易造成「未过期误接管」。  
- **可用性：** 锁等待跨越到期点时，仍用旧 `now_iso` 可能导致「壁钟已过期却判定未过期」而 DENY（L-L-11 场景）。  
- **Renew 写入：** 外取 `server_now` 后久等锁，提交的 `now+TTL` 可能已接近或早于真实壁钟 → 租约「刚续即过期」，放大抖动。  
- **安装新 Owner：** 第二段事务独立 `utc_now()`，与 fence 段时钟不一致，规范自称「权威」但不满足「同事务单值」。

### 是否阻断编码

**是（High，合入 takeover/renew 前必须改规格）：** 伪代码改为在 `BEGIN IMMEDIATE` 之后、比较/写入之前取**一次** `server_now`；安装段同理；定义回拨检测（阈值/动作）或显式声明「仅依赖 OS UTC、不做回拨检测」并列入 Limitations 流程（本轮不改冻结正文则可在规格写 V1 决定）。

---

## C1-R2：Lease 过期与 Permit — **High**

### 依据

| 位置 | 内容 |
| --- | --- |
| Spec §4.2 | V1：**允许**原 Owner 在 token 仍有效时对**已过期** Lease 自救 Renew |
| Spec §7 | Permit「**可选**」额外 `!expired` |
| Plan §3.5 | acquire **不**检查 `claim_lease_until` |
| Spec 硬原则 | 过期只打开 Reclaim；不授予**新** Worker 权 |

### 判定

| 检查项 | 结果 |
| --- | --- |
| 原 Worker 过期后续租 | V1 **允许**（自救） |
| 过期后直接新 Tool | Plan/Spec 下 **可以**（token 未 fence 且 Permit 不检 until） |
| Permit 同事务检 Lease | **未要求**（与「可选」矛盾） |
| Resume 须先 Renew | 仅「建议」；**非强制** |
| Renew vs Takeover 并发 | §5.5 **闭环**（CAS 单胜） |

### 主计划 vs Lease Spec

§3.5 与 Spec §7 **不一致**：一个完全不检，一个称可选。C1 要求「重点检查是否一致」→ **未通过一致性门禁**。

安全含义：过期≠失权；在被 fence 前，过期 Owner 仍可 `docker exec`。若产品意图如此，须**删掉「可选」并写死**；若意图为过期禁新 Tool，则 §3.5 必须同事务 `!is_lease_expired`，且 Resume 强制 Renew（L-L-12）。

### 是否阻断

**是（High）：** 编码前必须二选一写死，并改 Plan §3.5 与测试预期对齐。不构成「双 Writer」，但构成 C1 规格歧义。

---

## C1-R3：NULL Lease 条件 — **大体闭环（Low 残留）**

### 依据

| 位置 | 内容 |
| --- | --- |
| Spec §5.1 | `claim_lease_until is NULL → expired True`；`token_hash NULL → True` |
| Spec §5.6 CAS | `(claim_lease_until IS NULL OR claim_lease_until < ?)` |
| Spec §2.2 | NULL 措辞「可被拒绝或视为已过期」稍软，但 §5.1 已定 |

### 判定

谓词与 Takeover CAS **一致**；未把 NULL 与 `< timestamp` 混用。  
新 Owner 安装写入 `now+TTL`。  
旧行 NULL → 视为过期可 fence（Migration 兼容方向正确）。

### 是否阻断

**否**（建议统一 §2.2 措辞为「等同已过期」）。补 L-L-14。

---

## C1-R4：RECLAIMING 与 Reclaimer 身份 — **Critical / 阻断**

### 依据

| 位置 | 内容 |
| --- | --- |
| Spec §7.1 `route_ownership` | `RECLAIMING`：`worker_id == claim_owner` **或** `is_designated_reclaimer(...)` |
| Spec §5.6 安装 CAS | `WHERE status='RECLAIMING' AND claim_token_hash IS NULL` — **无** fence 发起者谓词 |
| Spec §5.4 | fence 后 `claim_owner` **仍为旧 Owner**（直至安装） |
| 全文 | **无** `reclaim_owner` / `fence_worker_id` / `reclaim_epoch` 字段 |

### 判定

| 检查项 | 结果 |
| --- | --- |
| 谁可继续 RECLAIMING | **歧义**：旧 `claim_owner`（token 已失效）仍匹配 `worker_id == claim_owner`；`is_designated_reclaimer` **未定义** |
| 旧 claim_owner 误认为合法 Reclaimer | **是**（按字面 route） |
| Reclaimer 持久化身份 | **无** |
| Reclaimer 崩溃恢复 | 仅暗示「他者可继续」；无安全恢复协议 |
| 多 Reclaimer 防重复安装 | 安装 CAS 单胜可防**双行写入**；**不能**防「非 fence 胜者安装」 |
| 单一 CAS 安装新 Owner | 有 CAS；**缺**绑定胜者 |

### 攻击/失败路径（设计层）

```text
Worker B：合法 LeaseProof → fence 成功（RECLAIMING, token_hash=NULL）
Worker B：崩溃于 interrupt 之后、安装之前
Worker C：未持有本次 fence 胜者身份，观测到 RECLAIMING
       → interrupt/confirm（或坐享 B 已停）
       → 安装 CAS 成功 → C 获得新 token / 执行权
```

旧 Owner A 在 RECLAIMING 下亦可走 `continue_reclaim`（route 匹配 claim_owner），存在**错误 Reclaimer 权限**面（L-L-16）。

任务书明确：**不能只依赖未定义的 `is_designated_reclaimer()`** — **违规。**

### 是否阻断编码

**是（Critical）。** 必须增加例如：

- fence 事务写入 `reclaim_owner` / `reclaim_fence_id`；  
- `continue_reclaim` / 安装 CAS 要求 `reclaim_owner=?`（或可证明的继承协议 + 新 LeaseProof 变体）；  
- 明确旧 `claim_owner` 在 RECLAIMING **不是**默认 Reclaimer；  
- 删除或定义 `is_designated_reclaimer`；  
- 测试 L-L-15/16/18。

---

## C1-R5：LeaseProof 与授权边界 — **High**

### 依据

| 位置 | 内容 |
| --- | --- |
| Spec §5.2–5.3 | Proof = 状态快照；过期仅服务端判定；「任意」持合法 proof 的 Worker 可发起 fence |
| Spec §5.3 | Scanner/运维同 API；匿名否 |
| 全文 | **无** Execution / Assignment / Project / Tenant 授权检查 |
| 全文 | **无** Worker 身份认证（如何证明 `new_worker` / 调用方即该 ID） |

### 判定

| 检查项 | 结果 |
| --- | --- |
| Proof 用途 | **主要是 CAS 乐观并发快照**（非签名授权）— 已写明 |
| 谁可 Takeover | 「任意 Worker + 有效 proof」— 宽；与 Round3「仅 Scanner/调度器/…」选项未收窄 |
| Worker 身份认证 | **未定义** |
| Exec/Assignment/Tenant 约束 | **未定义** |
| 伪造时间 | 正确拒绝（服务端 now） |
| 伪造过期快照 | 快照不匹配或未过期 → DENY — **闭环** |

### 是否阻断

**High：** 在 R4 修复前，仅靠 proof 快照不足。R4 关闭后，仍须补：**调用方 Worker 认证** + **至少 Tenant/Execution 范围授权**（或显式 V1：「同 DB 可信控制面内任意编排器可 reclaim」并书面接受威胁模型）。否则 L-L-17 无法判定预期。

---

## 测试矩阵

### 已有 L-L-01…10

覆盖心跳、旧 token/epoch、未过期接管、伪造 proof、并发 takeover、heartbeat vs takeover、未停禁发 token、STOP_FAILED、时钟/事务失败 — **方向合格**；全部 **NOT_RUN**。

### 缺失（任务书建议）— 规格/矩阵均未纳入

| ID | 场景 | 与本轮缺口关系 |
| --- | --- | --- |
| L-L-11 | 等写锁期间跨越到期点 | C1-R1 |
| L-L-12 | 过期未 Takeover，旧 Worker 直接 Tool | C1-R2 |
| L-L-13 | 过期自救 Renew vs Takeover | 部分被 L-L-07 覆盖；须显式过期自救 |
| L-L-14 | `claim_lease_until=NULL` Takeover | C1-R3 |
| L-L-15 | Reclaimer 在 STOPPED 后、安装前崩溃 | C1-R4 |
| L-L-16 | 旧 claim_owner 在 RECLAIMING 请求继续 | C1-R4 |
| L-L-17 | 未授权 Worker 持正确快照 Takeover | C1-R5 |
| L-L-18 | 两 Reclaimer 同时安装新 Owner | C1-R4 |

**要求：** Agent A 修订矩阵时纳入 L-L-11…18，并保持 NOT_RUN 直至实现。

---

## 对 Agent A 的退回清单

1. fence 时持久化 Reclaimer 身份；安装 CAS 绑定该身份；定义崩溃继承；删除未定义 `is_designated_reclaimer`。  
2. `server_now` 移入写锁后；单操作单时间值；写清回拨策略。  
3. 统一 Permit：强制检 `!is_lease_expired` **或** 明文「过期不禁 Tool、仅开 Takeover 门」并改掉「可选」。  
4. Resume 是否强制 Renew 写死。  
5. Worker 认证 + Tenant/Execution 授权（或书面威胁模型）。  
6. 矩阵补 L-L-11…18。

---

## 范围

未要求改 B4 Dispatcher、Orphan Scanner、冻结 Limitations、产品代码 — **合规**。  
Agent B **不**批准产品编码或合入 takeover。
