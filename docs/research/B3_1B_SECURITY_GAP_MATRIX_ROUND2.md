# B3.1b 实施计划 — 安全缺口矩阵（Round 2）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 对照：修订版 Plan / Dependency / Inspect Mapping / Host I/O / Test Matrix + 基线源码  
> 前次：`B3_1B_SECURITY_GAP_MATRIX.md`（REJECTED 输入）  
> **必须在编码前关闭** = 计划须写清且有验收方法

| ID | 问题 | Round1 | Round2 计划覆盖 | 文档/源码 | 设计闭环 | 验收测试 | 严重程度 | 阻断编码 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GAP-A1 | disp_* ≠ att_*；生产不建 Attempt | Critical | ER + Worker Claim 创建 Attempt + `queue_delivery_id` UNIQUE | Plan §2；Dep Map §2；`[S]` runtime 仍无 Attempt | **是** | NEW-01/03 `[P]` | — | 否（设计层） |
| GAP-A2 | 重复投递 / 崩溃恢复 / 接管未定义 | Critical | 投递幂等有；**CLAIMED/RUNNING 续跑与 claim_attempt 矛盾**；FAILED 策略空 | Plan §2.5–2.6；`[S]` `claim.py` 仅 PENDING | **否** | NEW-01/02 不足 | **Critical** | **是** |
| GAP-A3 | Attempt 失败仍跑 legacy | High | Claim 失败禁 create | Plan §2.5 | **是** | NEW-03 `[P]` | — | 否 |
| GAP-A4 | workspace_key↔物理路径 | High | `exec/{id}` + sandbox path；方案 B | Plan §2.5/§5 | **是** | NEW-12 `[P]` | — | 否 |
| GAP-B1 | create→bind 崩溃归属 | Critical | Name/labels `recover_container` | Plan §3 | **大体是** | NEW-04/05 `[P]` | Medium 残留 | 否* |
| GAP-B2 | CAS 失败清理容器 | High | stop+remove | Plan §3.1–3.2 | **是** | NEW-06 `[P]` | — | 否 |
| GAP-B3 | API 丢响应 / **API 失败当空** | High | recover 意图有；**API error≠NotFound 未写死** | Plan §3.2 vs §6.2 | **否** | 缺专用行 | **High** | **是** |
| GAP-C1 | CAS≠进程停 | Critical | 确认停止时序重写 | Plan §4 | **进程侧是** | NEW-07..11 | — | 见 C4 |
| GAP-C2 | 新 Writer 前未 confirmed stop | Critical | 确认前保留写保护 | Plan §4.2 | **是** | NEW-07/08/09 | — | 否 |
| GAP-C3 | 旧 exec 仍写 live 验收 | Critical | 矩阵补行 | NEW-07/08 `[P]` | 设计是 | 未跑 | — | 否（计划） |
| **GAP-C4** | **无 Worker fencing 身份；旧 Worker 新 Tool** | （新识别） | ToolExecutor **无** claim_owner/token；generation 同行不可变 | Plan §7.1；`[S]` `acquire_permit` | **否** | **无** | **Critical** | **是** |
| GAP-D1 | 物理路径未决议 | High | **方案 B** | Plan §5；Host I/O | **是** | NEW-12 | — | 否 |
| GAP-D2 | 超时早释锁 | Critical | 确认停后才 release | Plan §4.3/§7.1 | **是** | NEW-09..11 | — | 否 |
| GAP-E1 | SUCCEEDED 先于 stop | Critical | stop≫SUCCEEDED | Plan §6 | **是** | NEW-13 | — | 否 |
| GAP-E2 | STOP_FAILED 禁交付 | OK | 保持 | artifact_gate `[S][T]` | **是** | T-1B-15 | — | 否 |
| GAP-E3 | remove vs running | Medium | remove_pending vs 未停 | Plan §6.2 | **是** | NEW-14 | — | 否 |
| GAP-F1 | inspect 映射表 | High | 独立映射文档 | DOCKER_INSPECT_MAPPING | **大体是** | NEW-18 | — | 否 |
| GAP-F2 | CPU/Mem/PID/ports/devices | High | 已入表 | 同上 | **大体是** | NEW-18 | — | 否 |
| **GAP-F4** | Namespace / DeviceRequests / Sysctls / 限额范围 / nnp·seccomp 精确性 | （Round2） | **缺或弱** | 映射表全文 | **否** | NEW-18 未点名 | **High** | **是**（补表或 Limitations+DENY） |
| GAP-F3 | Mock≠DOCKER_PASS | OK | 保持 | Matrix §0 | **是** | 纪律 | — | 否 |
| GAP-G1 | 宿主机 Agent I/O | High | 入口表 | HOST_IO_BOUNDARY | **是** | NEW-16 | — | 否 |
| GAP-G2 | Artifact 收集边界 | High | stopped+只读+hash | Host I/O §3 | **是** | NEW-17 | — | 否 |
| GAP-H1 | 超时≠kill | High | 确认停后终态 | Plan §4.3/§7.1 | **是** | NEW-10/11 | — | 否 |
| GAP-H2 | max_inflight=1 | Medium | 保留 | Plan §7.1 | 部分（原子性弱） | F 扩展 | Medium | 建议补 |
| **GAP-H3** | inflight+acquire+insert 非明示同事务 | （Round2） | 顺序伪代码 | Plan §7.1；`[S]` acquire 含 insert | **弱** | 无 | **High** | 建议阻断至写明 |
| GAP-T1 | 矩阵缺 Critical 场景 | Critical | NEW-01..18 | SECURITY_TEST_MATRIX | 计划是 | 全 NOT_RUN | — | 否（计划） |
| **GAP-T2** | 缺旧 Worker 持旧 request 新 Tool / API error recover / resume CAS 测试 | （Round2） | 无 | Matrix §3 | **否** | **缺** | **Critical/High** | **是** |

\*GAP-B1 在 B3 核心路径上可接受；完整 Scanner 仍属 B3.3。

---

## Round2 汇总

| 严重程度 | 仍须计划关闭（阻断或条件阻断） |
| --- | ---: |
| Critical | **GAP-A2，GAP-C4，GAP-T2（部分）** |
| High | **GAP-B3，GAP-F4，GAP-H3** |
| 已实质关闭（设计层） | A1/A3/A4，B2，C1–C3（进程侧），D*，E*，G*，H1，F1/F2 大部，T1 计划 |

**结论输入：** 仍有未控制 Critical（Worker fencing + Attempt 恢复状态机）→ 审批 **REJECTED**（见 `B3_1B_APPROVAL_DECISION_ROUND2.md`）。
