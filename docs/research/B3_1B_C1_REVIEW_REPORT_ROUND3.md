# B3.1b Worker Lease — C1 再审报告（Round3 输入 · Agent B）

> 角色：Agent B（Independent QA / Architecture Reviewer）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 前次结论：[`B3_1B_C1_DECISION.md`](./B3_1B_C1_DECISION.md) = **C1_REJECTED**  
> 本轮输入状态：`C1_READY_FOR_REVIEW_ROUND3`  
> **本轮：** 未改产品代码 · Migration · 冻结 Known Limitations · 未跑 Docker Live

### 审查输入（SHA256 核验 · 全部 OK）

| SHA256 | 文件 |
| --- | --- |
| `D41130A866A16E3534325417AAC6435C8904BBAC4B9A3FD0B2736E5B018A3967` | `B3_1B_WORKER_LEASE_SPEC.md` |
| `A1D9D6C928F2AB85EAC39AEAD33CD0CAE388B73A544E3C02B79A3CAA7DA5A421` | `B3_1B_RECLAIM_OPERATION_SPEC.md` |
| `FD00899B46E47FCACFF439C0403FC30494FC0696D11530D974D56F3C72E933D6` | `B3_1B_DOCKER_OPERATION_BROKER.md` |
| `E8F3BFAA90D9D00EE2BC82BBE745342BEE32EA70BFB61DCA11BD2D4EA528A577` | `B3_1B_IMPLEMENTATION_PLAN.md` |
| `6D77373F9697A132E927917731CD48357C0C42852A908486D1AF67666A688270` | `B3_1B_DEPENDENCY_MAP.md` |
| `FA05CDF16A016FF1F8B06761CDF2EB11E555350B69D1709701683AFCFB2989B8` | `B3_1B_SECURITY_TEST_MATRIX.md` |

证据标记：`[D]` 规格 · `[S]` 基线源码 · `[P]` 计划测试 NOT_RUN · `[U]` 未验证

---

## 总体意见

**C1_CONDITIONAL — Critical（G7–G9）设计已闭环；仍有可控编码门禁，不得宣称 Lease 已验收或合入 takeover。**

相对 `C1_REJECTED` 退回项，本轮修订在**规格层**关闭了：

1. 持久化 `reclaim_owner` / `reclaim_epoch` / `reclaim_token_hash`；删除未定义 `is_designated_reclaimer`；`route_ownership` 仅 `reclaim_creds` 或 `takeover_reclaim_operation`。  
2. `install_new_claim_owner` 在同一 `BEGIN IMMEDIATE` 内断言 `reclaim_*` 全匹配 + 类型化停止证据。  
3. 权威时间改为锁内单次读取；回拨策略改为 V1 明确「不做复杂护栏、依赖运维时钟」。  
4. Permit / Plan §3.5 **强制** `!is_claim_lease_expired`。  
5. Docker Operation Broker + 类型化停止证据（BOUND / DISCOVERED / ABSENT）关闭 Engine TOCTOU / 空 ID 伪停路径。  
6. Worker Credential 认证契约 + L-L-11…27 矩阵行。

残留项均为**可控条件**（实现门禁 / ACL 表细化 / 测试 NOT_RUN），不构成「谁是 Reclaimer」类 Critical 歧义 → 降级为 **C1_CONDITIONAL**，**非** C1_CLOSED，**非** 批准编码合入 takeover。

---

## 前次 Critical 闭环（C1-G7 / G8 / G9）

| 前次问题 | 本轮证据 `[D]` | 判定 |
| --- | --- | --- |
| `is_designated_reclaimer` 未定义 | Reclaim §1.4 / §10；Lease §358：已删除 | **设计关闭** |
| 无持久化 Reclaimer；安装不绑定 fence 胜者 | Reclaim §2 `reclaim_owner`；§3 fence 写入；§8 install `assert reclaim_* 全匹配` | **设计关闭** |
| 旧 `claim_owner` 默认可 `continue_reclaim` | Reclaim §10：RECLAIMING 仅 reclaim_creds 或 takeover；≠ claim_owner 自动资格 | **设计关闭** |

残余文档债（**Low，不阻断 C1_CONDITIONAL**）：§8 `UPDATE … WHERE` 伪代码省略列名——编码时 **WHERE 必须显式**含 `reclaim_owner/epoch/token_hash`（同事务 assert 已足够防并发，但 CAS 列应写死防实现漂移）。

---

## C1-R1：权威时间 — **设计关闭（条件：实现遵守）**

| 检查项 | 结果 |
| --- | --- |
| `server_now` 在写锁内取得 | **是**（Lease renew/fence；Reclaim persist/install） |
| 同事务单值 | **是**（意图写死） |
| 回拨策略 | **是**（V1：不做复杂护栏；运维保证；非 aware-UTC → fail-closed） |
| 命名一致性 | **Low**：`utc_now()` vs `read_authority_clock(conn)` 混用 — 编码统一即可 |

---

## C1-R2：Permit × Lease — **设计关闭**

| 检查项 | 结果 |
| --- | --- |
| Spec 强制 `!expired` | **是**（Lease §6） |
| Plan §3.5 对齐 | **是**（`assert not is_claim_lease_expired`） |
| 过期自救 Renew 与禁新 Tool | **一致** |

---

## C1-R4 / GAP-L2：Docker / 停止证据 — **设计关闭（实现门禁）**

Broker：Worker **禁止**持 socket；`submit_docker_op` 绑 epoch/token；接管 → cancel → `FENCED_ABORTED`；未 drain / `side_effect_uncertain` → 禁 install。  
停止证据：`BOUND_STOPPED` / `DISCOVERED_STOPPED` / `ABSENT_CONFIRMED`；空 ID 伪停 DENY。

---

## C1-R5 / GAP-L3：认证与授权 — **设计部分关闭（CONDITIONAL 主因之一）**

| 项 | 状态 |
| --- | --- |
| Credential 验签 / 过期 / 撤销 | Lease §8 契约完整；**本轮不实现** `[D]` |
| `authorize_same_execution` / `may_operate_execution` | 有入口；**ACL 表未钉死** → 编码前补决策表 |
| L-L-24/25 | 已入矩阵，**NOT_RUN** |

威胁模型：控制面可信 + Credential 边界已声明；跨 Tenant DENY 有测试意图。未写死 ACL 前不得标 C1_CLOSED。

---

## 测试矩阵（C1-G15）

L-L-01…27 已覆盖前次缺口与 Broker/Credential/证据类型；**全部 NOT_RUN**。计划完备 ≠ 验收通过。

建议优先实现门禁用例：L-L-15/16/18/19（身份）、L-L-21…23（Broker fence）、L-L-24/25（Credential）、L-L-26/27（证据）。

---

## 源码对照 `[S]`（基线仍无 Lease）

`claim.py` 仍 PENDING-only；Permit 无 lease；`utc_now` 为进程壁钟。与修订规格差距属**预期未实现**，不推翻设计闭环，但确认：**零产品代码可声称满足 C1**。

---

## 结论输入

- Critical 设计歧义：**无**  
- 可控残留：Credential/Broker 实现门禁、ACL 细化、install WHERE 列显式、L-L-* 绿灯、文档小债  
- → **C1_CONDITIONAL**（见 Decision）
