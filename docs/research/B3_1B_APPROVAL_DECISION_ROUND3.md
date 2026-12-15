# B3.1b 实施计划 — 第三轮审批决定（Agent B）

> 日期：2026-12-06  
> 审查基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> Round1 / Round2：**REJECTED**  
> 本轮输入：`PLAN_REVISION_READY_FOR_REVIEW`（Agent A Round3 修订）  
> 配套：[`B3_1B_PLAN_REVIEW_ROUND3.md`](./B3_1B_PLAN_REVIEW_ROUND3.md) · [`B3_1B_SECURITY_GAP_MATRIX_ROUND3.md`](./B3_1B_SECURITY_GAP_MATRIX_ROUND3.md)

---

## 最终审批结论

# **CONDITIONAL APPROVAL**

Round2 阻断用 **Critical**（Worker fencing / Attempt 恢复状态机）在修订计划中已有可执行伪代码、状态表与对应计划测试行，**设计层关闭**。

**Agent B 不自行批准开始编码。**  
产品负责人可依据本结论决定是否允许 Agent A 进入 B3.1b 编码；若批准，必须遵守下文 **编码准入条件**。不满足条件的 PR / 能力不得合入或不得宣称通过。

本结论 **不是**：

- APPROVED（无条件）  
- DOCKER_PASS / Live 隔离签收  
- B3.1a 以外能力的自动放行  
- 对冻结 Known Limitations 的修改授权

---

## 关闭依据（相对 Round2）

| 项 | 结论 |
| --- | --- |
| R1 / GAP-C4 fencing | 设计关闭：`claim_owner`+`claim_epoch`+`claim_token`；旧 token 先失效；新 token 仅 confirmed stop 后；Permit 同事务校验 |
| R2 / GAP-A2 状态机 | 设计关闭：claim≠resume≠takeover≠reclaim；FAILED/STOP_FAILED/SUCCEEDED 同 delivery 政策明确 |
| GAP-B3 UNKNOWN | 设计关闭：仅 NOT_FOUND→NEED_CREATE |
| GAP-F4 Baseline | 设计关闭：Namespace/DeviceRequests/Sysctls/RANGE/nnp/seccomp profile |
| GAP-H3 原子性 | 设计关闭：单 `BEGIN IMMEDIATE` |
| GAP-T2 | 计划行 R3-01…16 已补；执行 NOT_RUN |

强制场景（B 接管后 A 持旧 token 发新 Tool → DENY、零 exec）在 Plan §3.3–3.5 与 R3-01/03 有设计+计划验收。

---

## 编码准入条件（CONDITIONAL）

进入编码前或 **最迟于** 实现 `takeover_attempt` / `resume_attempt` 的同一 PR 内必须关闭：

### C1 — Worker Lease 规格（GAP-L1，High）

写成可编码定义，至少包括：

1. 持久化字段（例如 `claim_lease_until`）与心跳/续租规则；  
2. 权威时间源（DB 时间 vs Worker 自报）；  
3. `lease_proof` 内容与校验算法（谁可主张过期：仅 Scanner / 调度器 / 持证明的 Worker）；  
4. resume vs takeover 路由判定；  
5. 对应 L-FC 测试（伪造 lease_proof 必须 DENY）。

**未关闭 C1 不得合入 takeover 路径。**

### C2 — 测试门禁

- R3-01…05、R3-11…14 及 NEW-01/03/07…11 在声明对应能力前必须有自动化证据。  
- L-LIVE 仅 Linux+Docker；Mock ≠ DOCKER_PASS。

### C3 — token / reclaim 实现约束

- `claim_token` 禁止进入普通日志、工具 stdout、对外 API 错误详情。  
- 修订基线 `reclaim_attempt`：确认停止前保留写保护（计划已强制，编码必须落地）。  
- `recover_container`：禁止将宽泛 Exception 映射为空列表。

### C4 — 范围

不得借本审批扩大至 B4 跨进程 claim 证明、完整 Orphan Scanner、Windows Live 签收或修改 B1/B2/B4 既有结论。

---

## 若条件被违反

任一 Critical 回归（例如 Permit 仍不校验 token、非 PENDING 滥用 `claim_attempt`、UNKNOWN→NEED_CREATE、未停即 SUCCEEDED）→ 本 CONDITIONAL APPROVAL **自动失效**，退回 REJECTED 等价处理，直至再审。

---

## 允许的下一步

1. **产品负责人：** 决定是否授权 Agent A 在 C1–C4 约束下编码。  
2. **Agent A：** 仅在负责人授权后改产品代码；先落地 Migration（delivery UNIQUE、epoch/token、lease 字段）与 fencing/状态机/UNKNOWN，再 Live。  
3. **Agent B：** 编码后按矩阵做独立 QA；计划层 CONDITIONAL ≠ 实现层 PASS。

---

## 冻结记录

| 项 | 值 |
| --- | --- |
| 基线 SHA | `86164a0d96ee7a4e731bad5d0e0654eeb0288b94` |
| 源码 Worktree | `%TEMP%\b3-1b-plan-r3-86164a0`（干净） |
| Round1 / Round2 | REJECTED / REJECTED |
| Round3 | **CONDITIONAL APPROVAL** |
| 产品代码本轮 | 未修改 |
| 冻结 Limitations | 未修改 |
| Docker Live 本轮 | 未执行 |
| 计划测试 | 全部 NOT_RUN |
