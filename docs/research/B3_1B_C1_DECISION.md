# B3.1b Worker Lease — C1 专项审批决定（Agent B）

> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> Round3：CONDITIONAL APPROVAL（条件 C1）  
> 配套：[`B3_1B_C1_REVIEW_REPORT.md`](./B3_1B_C1_REVIEW_REPORT.md) · [`B3_1B_C1_GAP_MATRIX.md`](./B3_1B_C1_GAP_MATRIX.md)

---

## 最终结论

# **C1_REJECTED**（历史轮次 · 已被再审取代）

> **再审更新（2026-12-06）：** 见 [`B3_1B_C1_DECISION_ROUND3.md`](./B3_1B_C1_DECISION_ROUND3.md) → **C1_CONDITIONAL**。  
> 下文保留为 REJECTED 轮次冻结记录，不再作为当前 C1 状态。

**GAP-L1 / Round3 条件 C1 未关闭。**（本句仅描述本文件签发时状态）

**禁止**依据本轮（REJECTED）规格合入 `takeover_attempt` / Reclaim 完成安装 / 宣称 Worker Lease 已验收。

Agent B **不**批准产品编码、Migration 实施或放宽 Round3「未关闭 C1 不得合入 takeover」约束。（再审后仍不批准 takeover 合入；见 ROUND3 条件清单）

---

## 拒绝依据

### 1. Critical — Reclaimer 身份与安装 CAS（C1-R4 / C1-G7–G9）

- `route_ownership` 依赖未定义的 `is_designated_reclaimer(...)`。  
- fence 后 `claim_owner` 仍为旧 Owner，旧 Owner 字面可 `continue_reclaim`。  
- 安装新 Owner 的 SQL 仅要求 `status='RECLAIMING' AND claim_token_hash IS NULL`，**不绑定** fence 胜者。  

→ 非 fence 胜者可在确认停止后抢装新 token，构成**越权执行权授予**；非「仅剩可控双 Writer 条件」。

### 2. High — 权威时间在写锁外（C1-R1 / C1-G1–G2）

`renew_worker_lease` / `takeover_attempt` 在 `BEGIN IMMEDIATE` 前取 `server_now`；安装段再次 `utc_now()`；回拨护栏无算法。违反 C1-R1 强制检查；影响过期判定与续租写入一致性。

### 3. High — Permit 与过期策略不一致（C1-R2 / C1-G3）

Spec 允许过期自救 Renew，又写 Permit「可选」检 until；Plan §3.5 **完全不检**。过期 Owner 在未 fence 前可直接新 Tool。必须二选一写死，不得「可选」。

### 4. High — 授权边界（C1-R5 / C1-G10–G11）

LeaseProof 仅为快照；Worker 认证与 Tenant/Execution 授权未定义。与「任意 Worker + proof」叠加后威胁模型不清。

### 5. 测试不足（C1-G15）

L-L-01…10 方向正确但 **NOT_RUN**；任务书 L-L-11…18 未纳入矩阵。

---

## 已认可的进步（不足以降级为 C1_CONDITIONAL）

| 项 | 评价 |
| --- | --- |
| `claim_lease_until` / heartbeat / epoch / token_hash 字段 | 合格方向 |
| LeaseProof 快照 + 服务端过期判定（拒伪造时间） | 合格 |
| 过期≠直接发新 token；fence→stop→安装时序 | 合格意图 |
| Renew↔Takeover CAS 竞争叙述 | 合格 |
| NULL until 谓词与 CAS 对齐 | 合格 |
| 明文 token 不落库 | 合格 |

在 **C1-G7–G9** 关闭前，上述进步不能把结论提升为 `C1_CONDITIONAL`（规则：Critical 歧义 → REJECTED）。

---

## 再次提交 C1 的最低门槛

1. 持久化 `reclaim_owner`（或等价）；安装 CAS 绑定 fence 胜者；定义崩溃继承；禁止未定义 `is_designated_reclaimer`；明确旧 claim_owner 在 RECLAIMING 的权限（建议：**仅** drain/观察，非默认 Reclaimer）。  
2. 所有过期/续租比较用的 `server_now` 在写锁内单次读取；写清回拨策略。  
3. Plan §3.5 与 Spec 统一：强制 `!is_lease_expired` **或** 明文「过期不禁 Tool」。  
4. Worker 认证 + 范围授权（或签署威胁模型：可信控制面内任意编排器）。  
5. 矩阵纳入 L-L-11…18；保持 NOT_RUN 直至实现。

满足后可申请 **C1 再审**（可能 `C1_CONDITIONAL` 或 `C1_CLOSED`）。

---

## Round3 总审批含义

Round3 **CONDITIONAL APPROVAL** 仍然有效作为「计划层大方向」，但其中 **C1 子条件保持未满足**。  
产品负责人若授权其他 B3.1b 非 takeover 准备工作，**不得**包含 takeover/Reclaim 安装路径合入。

---

## 冻结记录

| 项 | 值 |
| --- | --- |
| 基线 SHA | `86164a0` |
| 源码 Worktree | `%TEMP%\b3-1b-c1-86164a0` |
| C1 结论 | **C1_REJECTED** |
| 产品代码 / Migration / 冻结 Limitations | 未修改 |
| Docker Live / L-L 测试 | 未执行 / NOT_RUN |
