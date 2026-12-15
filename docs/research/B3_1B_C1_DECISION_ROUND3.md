# B3.1b Worker Lease — C1 再审决定（Round3 输入 · Agent B）

> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 前次：[`B3_1B_C1_DECISION.md`](./B3_1B_C1_DECISION.md) = **C1_REJECTED**  
> 配套：[`B3_1B_C1_REVIEW_REPORT_ROUND3.md`](./B3_1B_C1_REVIEW_REPORT_ROUND3.md) · [`B3_1B_C1_GAP_MATRIX_ROUND3.md`](./B3_1B_C1_GAP_MATRIX_ROUND3.md)

---

## 最终结论

# **C1_CONDITIONAL**

**GAP-L1 Critical（G7–G9）在规格层已关闭。**  
**不**批准据此合入 `takeover_attempt` / Reclaim 安装路径，**不**批准宣称 Worker Lease 已验收。

Agent B **仍不**批准产品编码合入 takeover、Migration 上线或放宽 Round3「未满足 C1 条件不得合入 takeover」约束——本决定仅将 C1 从 **REJECTED** 降为 **CONDITIONAL**，条件如下。

---

## 条件清单（全部满足前保持 CONDITIONAL）

| # | 条件 | 关闭方式 |
| --- | --- | --- |
| 1 | 实现 Docker Operation Broker；Worker 无 Engine socket | 编码 + L-L-21…23 |
| 2 | 实现 Worker Credential 验签/过期/撤销入口 | 编码 + L-L-24 |
| 3 | 钉死 `may_operate_execution` / 跨 Tenant·Execution ACL 决策表 | 规格补丁或实现 ADR + L-L-25 · **终审：[`B3_1B_ACL_DECISION.md`](./B3_1B_ACL_DECISION.md) = CONDITIONAL（B.2 未关）→ #3 不关闭** |
| 4 | `install_new_claim_owner` UPDATE WHERE **显式**含 `reclaim_owner`/`reclaim_epoch`/`reclaim_token_hash`（及证据列） | 编码审查 |
| 5 | 相关 L-L（至少身份/Broker/Credential/证据：15–19, 21–27）**PASS** 后才可宣称 C1 验收 | 测试报告 |
| 6 | 产品代码 / Migration 仍受 Round3 总审批约束；Agent B 未授权开工 takeover | 流程 |

满足 1–5 后可申请 **C1_CLOSED** 再审（实现对照，非仅文档）。

---

## 相对 C1_REJECTED 的变更

| 拒绝依据 | 本轮 |
| --- | --- |
| Critical Reclaimer 身份 / 安装 CAS | **设计关闭** |
| 权威时间锁外 | **设计关闭** |
| Permit 可选 / Plan 不一致 | **设计关闭** |
| 认证与授权缺失 | **契约有；实现+ACL 仍为条件** |
| 矩阵缺 L-L-11…18 | **已扩至 L-L-27；NOT_RUN** |

---

## Round3 总审批含义

Round3 **CONDITIONAL APPROVAL** 继续有效。  
**C1 子条件：由未满足（REJECTED）→ 有条件满足（CONDITIONAL）。**  
非 takeover 准备工作仍不得夹带 takeover/Reclaim 安装合入。

---

## 冻结记录

| 项 | 值 |
| --- | --- |
| 基线 SHA | `86164a0` |
| 输入六文档 SHA256 | 与用户钉扎值一致（已核验） |
| C1 结论 | **C1_CONDITIONAL** |
| 产品代码 / Migration / 冻结 Limitations | 未修改 |
| Docker Live / L-L | 未执行 / NOT_RUN |
| 是否批准 coding 合入 takeover | **否** |
