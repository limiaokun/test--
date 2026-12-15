# B3.1b Worker Lease — C1 缺口矩阵（Round3 再审 · Agent B）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 输入 SHA：见 [`B3_1B_C1_REVIEW_REPORT_ROUND3.md`](./B3_1B_C1_REVIEW_REPORT_ROUND3.md)  
> 对照前次：[`B3_1B_C1_GAP_MATRIX.md`](./B3_1B_C1_GAP_MATRIX.md)（C1_REJECTED）

| ID | 问题 | 前次 | 本轮设计闭环 | 验收 | 严重程度 | 阻断 takeover 合入 |
| --- | --- | --- | --- | --- | --- | --- |
| C1-G1 | `server_now` 锁外读取 | 否 | **是**（锁内单次） | L-L-11 `[P]` | — | 否（编码须遵守） |
| C1-G2 | 回拨护栏空 | 否 | **是**（V1 明确不做 + 运维假设） | — | — | 否 |
| C1-G3 | Permit vs Plan 不一致 | 否 | **是**（双方强制 !expired） | L-L-12 `[P]` | — | 否 |
| C1-G4 | Resume 是否先 Renew | 弱 | **是**（过期禁 Tool；Renew 自救路径） | — | Low | 否 |
| C1-G5 | Renew↔Takeover CAS | 是 | **保持** | L-L-07 `[P]` | — | 否 |
| C1-G6 | NULL until 谓词 | 是 | **保持** | L-L-14 `[P]` | — | 否 |
| **C1-G7** | `is_designated_reclaimer` | **Critical 否** | **是**（已删除） | L-L-15/16 `[P]` | — | 否 |
| **C1-G8** | 安装不绑定 fence 胜者 | **Critical 否** | **是**（`reclaim_*` + evidence） | L-L-18/19 `[P]` | — | 否* |
| **C1-G9** | 旧 claim_owner 默认可 reclaim | **Critical 否** | **是**（仅 reclaim_creds/takeover） | L-L-16 `[P]` | — | 否 |
| C1-G10 | Worker 认证 | High 否 | **契约是 / 实现否** | L-L-24 `[P]` | High→条件 | **是**（编码门禁） |
| C1-G11 | Exec/Tenant 授权 | High 否 | **部分**（入口有；ACL 未钉死） | L-L-25 `[P]` | Medium | **是**（补 ACL 表） |
| C1-G12 | 伪造 proof / 服务端过期 | 是 | **保持** | L-L-04/05 `[P]` | — | 否 |
| C1-G13 | token hash / 禁日志 | 是 | **保持** | 审计 | — | 否 |
| C1-G14 | 过期≠直接新执行权 | 依赖 G7–9 | **是**（fence→stop→install） | L-L-08 `[P]` | — | 否 |
| C1-G15 | 矩阵缺 L-L-11…18 | 否 | **是**（至 L-L-27） | 行在；**NOT_RUN** | — | 否（计划）/ **是**（宣称验收） |
| **C1-G16** | Docker TOCTOU / 直连 Engine | 新（GAP-L2） | **是**（Broker Spec） | L-L-21…23 `[P]` | — | **是**（实现门禁） |
| **C1-G17** | 空 ID / 伪停止证据 | 新（GAP-L4） | **是**（三类型证据） | L-L-26/27 `[P]` | — | 否（编码须遵守） |

\* G8：设计关闭；编码须把 `reclaim_owner/epoch/token_hash` **写入 UPDATE WHERE**（伪代码现用 `assert` + 省略 WHERE）。

---

## 汇总

| 类别 | 项 |
| --- | --- |
| Critical 未关闭 | **无** |
| 设计已关闭 | G1–G9, G12–G14, G15(计划), G16–G17(设计) |
| 可控条件（合入前） | G10 实现 Credential；G11 钉死 ACL；G16 实现 Broker；G8 WHERE 显式；全部相关 L-L 绿灯 |

**结论输入：** Critical 清零 → 非 REJECTED；实现/ACL/测试门禁仍在 → **C1_CONDITIONAL**（非 CLOSED）。
