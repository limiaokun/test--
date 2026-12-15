# B3.1b 实施计划 — 安全缺口矩阵（Round 3）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 对照：Round3 修订 Plan / Dependency / Inspect / Host I/O / Test Matrix + Worktree 基线源码  
> 前次：`B3_1B_SECURITY_GAP_MATRIX_ROUND2.md`

| ID | 问题 | R2 | R3 设计覆盖 | 文档/源码 | 设计闭环 | 验收测试 | 严重程度 | 阻断编码 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GAP-A2 | 恢复/接管状态机与 claim 矛盾 | Critical | claim/resume/takeover/reclaim + 全状态表 + FAILED 政策 | Plan §2.5–3.3；`[S]` claim 仅 PENDING | **是** | R3-06…10, NEW-01…03 `[P]` | — | 否 |
| GAP-C4 | 无 Worker fencing；旧 Worker 新 Tool | Critical | epoch/token；Permit 同事务；旧 token 先失效 | Plan §3 / §3.5；`[S]` permit 仍无校验 | **是** | R3-01…05,13 `[P]` | — | 否 |
| GAP-B3 | API 失败当空 → NEED_CREATE | High | FOUND/NOT_FOUND/UNKNOWN；禁空列表吞异常 | Plan §4.2 | **是** | R3-11/12 `[P]` | — | 否 |
| GAP-F4 | Namespace/DeviceRequests/Sysctls/RANGE/nnp/seccomp | High | Inspect 映射补齐 | DOCKER_INSPECT_MAPPING R3 | **是** | R3-15/16 `[P]` | — | 否 |
| GAP-H3 | inflight+acquire 非同事务 | High | 单 BEGIN IMMEDIATE | Plan §3.5 | **是** | R3-14 `[P]` | — | 否 |
| GAP-T2 | 缺 fencing/UNKNOWN/resume 测试行 | Crit/High | R3-01…16 | SECURITY_TEST_MATRIX | 计划是 | 全 NOT_RUN | — | 否（计划） |
| **GAP-L1** | **`lease_proof` / Lease 时钟与权威未规格化** | （新） | 仅函数名 `lease_expired`；无 `claim_lease_until`/心跳/谁可主张过期 | Plan §3.1/§3.3 | **弱** | 无专用行 | **High** | **条件阻断**（首批 takeover PR 前必须关闭） |
| GAP-L2 | claim_token DB 明文与运维导出面 | （新） | 禁日志；未写备份/调试导出策略 | Plan §2.1/§3.3 | 部分 | 审计清单 | Medium | 编码规范 |
| 其余 A1/A3/A4/B1/B2/C1–C3/D*/E*/F1–F2/G*/H1/T1 | R2 已关 | 保持 | — | **保持关闭** | 见前轮 | — | 否 |

---

## Round3 汇总

| 类别 | 数量 |
| --- | ---: |
| Round2 Critical 仍未设计关闭 | **0** |
| 新增 High 条件项（须编码前写死） | **1（GAP-L1）** |
| 计划测试未执行 | 全部 NEW/R3 = **NOT_RUN** |

**结论输入：** 无未控制 Critical → 可给 **CONDITIONAL APPROVAL**（见 `B3_1B_APPROVAL_DECISION_ROUND3.md`）；**不**等于 DOCKER_PASS 或自动开编码。
