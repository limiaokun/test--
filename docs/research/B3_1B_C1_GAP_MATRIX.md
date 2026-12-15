# B3.1b Worker Lease — C1 缺口矩阵（Agent B）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 对照：`B3_1B_WORKER_LEASE_SPEC.md` + Plan / Dependency / Matrix + Worktree 源码  
> Round3 条件：C1 / GAP-L1

| ID | 问题 | 规格覆盖 | 依据 | 设计闭环 | 验收测试 | 严重程度 | 阻断合入 takeover |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1-G1 | `server_now` 在 `BEGIN IMMEDIATE` 外读取；安装段再次 `utc_now()` | 部分（有权威时钟叙述） | Spec §4.2 / §5.6 `[D]`；`[S]` timeutil | **否** | L-L-10 弱；缺 L-L-11 | **High** | **是** |
| C1-G2 | 时钟回拨「护栏」无阈值/算法 | 提及 fail-closed | Spec §3.1 `[D]` | **否** | 无 | **High** | **是**（写死或显式放弃） |
| C1-G3 | Permit 是否检 Lease：Spec「可选」vs Plan §3.5 不检 | 矛盾 | Spec §4.2/§7；Plan §3.5 | **否** | 缺 L-L-12 | **High** | **是** |
| C1-G4 | Resume 是否强制先 Renew | 「建议」 | Spec §7 / §7.1 | **否** | 缺 | **Medium** | 建议是 |
| C1-G5 | Renew↔Takeover 并发 | §5.5 CAS | Spec §5.5 | **是** | L-L-07 `[P]` | — | 否 |
| C1-G6 | NULL `claim_lease_until` 谓词与 CAS | §5.1 / §5.6 一致 | Spec | **是** | 缺 L-L-14 | Low 措辞 | 否 |
| **C1-G7** | **`is_designated_reclaimer` 未定义** | route 依赖 | Spec §7.1 | **否** | 无 | **Critical** | **是** |
| **C1-G8** | **无持久化 Reclaimer；安装 CAS 不绑定 fence 胜者** | 安装仅 `RECLAIMING`+`token_hash IS NULL` | Spec §5.6 / §5.4 | **否** | 缺 L-L-15/18 | **Critical** | **是** |
| **C1-G9** | **RECLAIMING 下旧 `claim_owner` 仍可走 continue_reclaim** | route `worker_id==claim_owner` | Spec §7.1；fence 不改 owner | **否** | 缺 L-L-16 | **Critical** | **是** |
| C1-G10 | Worker 身份认证缺失 | 无 | Spec §5.3 | **否** | 缺 L-L-17 | **High** | **是** |
| C1-G11 | Exec/Assignment/Tenant 授权未定义 | 「任意 Worker+proof」 | Spec §5.3 | **否** | L-L-17 | **High** | 条件（或书面威胁模型） |
| C1-G12 | 伪造 proof / 服务端过期判定 | §5.2 | Spec | **是** | L-L-04/05 `[P]` | — | 否 |
| C1-G13 | token 改 hash、禁日志 | §2.2 | Spec | **是** | 审计清单 | — | 否 |
| C1-G14 | 过期≠直接授新执行权（fence→stop→token） | §5.4 时序 | Spec / Plan §3.3 | **是**（在 R4 修复前提下） | L-L-08 | — | 依赖 G7–G9 |
| C1-G15 | 矩阵缺 L-L-11…18 | 仅 L-L-01…10 | Matrix §5 | **否** | — | **High** | **是**（补计划行） |

---

## 汇总

| 严重程度 | 未关闭项 |
| --- | ---: |
| Critical | **C1-G7, G8, G9** |
| High | G1, G2, G3, G10, G11, G15 |
| Medium | G4 |

**结论输入：** 存在未控制 Critical（Reclaim/安装身份）→ **C1_REJECTED**。
