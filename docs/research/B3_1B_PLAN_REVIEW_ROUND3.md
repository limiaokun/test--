# B3.1b 实施计划 — 第三轮独立复审报告

> 角色：Agent B（Independent QA / Architecture Reviewer）  
> 日期：2026-12-06  
> 审查基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> Round1 / Round2：**REJECTED**  
> 本轮输入：Agent A Round3 修订（`PLAN_REVISION_READY_FOR_REVIEW`）  
> **本轮：** 未改产品代码 · 未启真实 Docker · 未改冻结版 Known Limitations

### 审查环境

| 项 | 值 |
| --- | --- |
| 源码 Worktree | `%TEMP%\b3-1b-plan-r3-86164a0` @ `86164a0`（起始 porcelain 空） |
| 计划文档 | 主工作区 `docs/research/B3_1B_*.md`（相对基线提交为未入库修订稿；Worktree 内无这些文件） |
| 源码对照 | Worktree 内 `b3/claim.py` / `permit.py` / `schema_b31a.py` |

证据：`[S]` 基线源码 · `[D]` Round3 设计 · `[P]` 计划测试（NOT_RUN） · `[U]` 未验证

---

## 总体意见

**CONDITIONAL APPROVAL — 允许在满足下文「编码准入条件」后，由产品负责人批准进入编码；Agent B 不自行开闸。**

Round3 对 Round2 阻断项做了**可核对的实质闭环**（非仅改标题）：

| Round2 阻断 | Round3 评价 |
| --- | --- |
| GAP-C4 Worker fencing | **设计关闭**：`claim_epoch`/`claim_token` + Permit 同事务；旧 token 在新 Tool 前失效；新 token 仅 confirmed stop 后发放 |
| GAP-A2 状态机 / claim 误用 | **设计关闭**：claim/resume/takeover/reclaim 分离；全状态表；禁止非 PENDING 调今日 `claim_attempt`；FAILED 同 delivery 禁自动重跑 |
| GAP-B3 API≠空列表 | **设计关闭**：FOUND / NOT_FOUND / UNKNOWN；禁 `except: return []` |
| GAP-F4 Baseline 缺项 | **设计关闭**：Namespace / DeviceRequests / Sysctls / RANGE / nnp 精确 / Seccomp 批准 profile |
| GAP-H3 原子性 | **设计关闭**：单 `BEGIN IMMEDIATE` 含 owner/epoch/token/inflight/insert |
| GAP-T2 测试 | **计划关闭**：R3-01…16；全部 **NOT_RUN** |

仍有 **High** 条件项（主要是 **lease_proof / Worker Lease 时钟与权威**未写成可编码规格），不构成未控制 Critical，但必须在编码前/首批 PR 写死并有测试。

真实 Docker Live：**本轮 NOT_RUN**；无 DOCKER_PASS。

---

## P0：Worker Ownership Fencing

### 文档 / 源码

| 项 | 位置 |
| --- | --- |
| 标识分层 | Plan §2.1 `[D]` |
| 四类操作 | Plan §3.1 `[D]` |
| takeover 伪代码 | Plan §3.3 `[D]` |
| Permit 同事务 | Plan §3.5 `[D]` |
| 基线缺口 | `[S]` `claim.py` 仅 PENDING+owner；`permit.acquire_permit` **无** token/epoch |

### 生命周期核对

| 阶段 | 设计 | 判定 |
| --- | --- | --- |
| 首次 Claim | `claim_epoch=1` + 新 `claim_token`；仅 PENDING | **闭环** |
| Resume | 同 Owner + 有效 token；**不**轮换 token | **闭环**（Lease「仍有效」依赖条件项） |
| Takeover | 先 `token=NULL`+`armed=0`+RECLAIMING → 停确认 → 再 epoch++/新 token | **闭环** |
| Reclaim 期间禁新 Tool | armed=0 + token 失效 → Permit DENY | **闭环** |
| 新 Owner 获 token 时机 | **仅** confirmed stop 之后 | **闭环** |
| Permit 同事务核验 | owner/epoch/token/container/armed/RUNNING/inflight | **闭环** |
| token 泄露面 | 禁普通日志/不可信工具输出；内存返回 | **可接受**；须编码审计（DB 明文存储为 V1 假设） |

### 强制场景

| 场景 | 预期 | 判定 |
| --- | --- | --- |
| B 接管后，A 用旧 attempt/gen/container/**旧 token** 发新 Tool | DENY；零 docker exec | **设计满足**（§3.4 + §3.5）；测试 R3-01/03/13 `[P]` |
| 同 att/gen/container，缺当前 epoch/token | DENY | **满足** |
| 旧 exec 未停时 Workspace | 写保护保持；不授新 Writer/arm | **满足**（§3.3/§5；R3-04） |

### 残留条件（High，非 Critical）

**`lease_proof` / `lease_evidence` 未规格化：** Plan 要求 `lease_expired(owner, lease_proof)` 与 resume「Lease 仍有效」，但 Migration **未**列 `claim_lease_until` / heartbeat；未定义权威时钟、谁可主张过期、与 B4/Scanner 关系。  
风险：错误实现导致擅自接管或永远无法接管。  
**编码准入条件 #1**（见审批决定）。

### 是否仍阻断（Critical）

**否**（相对 Round2 GAP-C4）。

---

## P0：Attempt Resume / Takeover / Reclaim 状态机

### 全状态表（Plan §3.2）核对

| 状态 | 设计要点 | 伪代码/失败路径 | 判定 |
| --- | --- | --- | --- |
| PENDING | 仅 `claim_attempt`；CAS 一胜 | 败者 FAIL_CLOSED；零 Docker | **闭环** |
| CLAIMED | resume 同 Owner；lease 失效→takeover | takeover §3.3 | **闭环*** |
| PROVISIONING | resume+recover；接管先 fence | UNKNOWN 不 create | **闭环** |
| RUNNING | resume；接管**必须**完整 reclaim 停确认 | §3.3 | **闭环** |
| RECLAIMING | 继续停确认；禁并行完成 takeover | status 门禁 + epoch CAS | **闭环** |
| SUCCEEDED | 永久禁同 delivery 自动重跑 | §2.6 | **闭环** |
| FAILED | 同 delivery **禁**自动重跑；须新 delivery+新 Attempt | §2.6 决定理由 | **闭环** |
| STOP_FAILED | 禁自动重执行；隔离；禁交付 | §2.6 / Gate | **闭环** |
| CANCELLED | 终态 | §2.6 | **闭环** |

\*resume/takeover 路由依赖 lease 规格（条件项）。

### 与基线 `claim_attempt` 关系

Round3 **明确禁止**对非 PENDING 调用今日 `claim_attempt`；续跑/接管改 `resume`/`takeover`。与 `[S]` 能力一致，**消除 Round2 自我否定**。

同 delivery 不第二 Attempt：`UNIQUE(queue_delivery_id)` + ensure 只 SELECT。  
新业务：新 delivery + 新 Attempt。  

测试：R3-06…10 + NEW-01…03 `[P]`。

### 是否仍阻断（Critical）

**否**（相对 Round2 GAP-A2）。

---

## P1：Docker UNKNOWN 恢复

### 文档

Plan §4.2；Dep Map §6；R3-11/12。

| 要求 | 判定 |
| --- | --- |
| daemon 不可用 / timeout / 403 / parse → UNKNOWN | **是** |
| 仅成功查询确认的 NOT_FOUND → NEED_CREATE | **是** |
| 禁止 `except: return []` | **明文禁止** |
| Get NotFound vs API error | **分离** |

### 是否阻断

**否**（设计关闭 GAP-B3）。实现时不得把 SDK 宽泛 Exception 映射成空列表——R3-11 必测。

---

## P1：Docker Inspect Baseline

### 文档

`B3_1B_DOCKER_INSPECT_MAPPING.md` Round3。

| 审查项 | 判定 |
| --- | --- |
| Namespace（pid/ipc/uts/…） | **有**；禁 host |
| DeviceRequests | **ABSENT 必检** |
| Sysctls | **ABSENT / 禁自定义** |
| CPU/Mem/PID **批准 RANGE** | **有**（非仅 >0） |
| no-new-privileges 精确启用 | **有**（拒 `=false`） |
| Seccomp 批准 profile | **有**（拒「仅非 unconfined」） |
| 镜像 digest / Env / Mount | **有** |
| 存在≠安全≠范围内 | EXIST/EQ/RANGE/ABSENT 分层 | **有** |
| 缺失 DENY | **有** |

冻结 Limitations **未改**（合规）；无法证明项计划层默认 DENY。

测试 R3-15/16 `[P]`。

### 是否阻断

**否**（设计关闭 GAP-F4）。

---

## 其他 Round2 保留项

方案 B、stop≫SUCCEEDED、Host I/O、超时持锁、create Name/labels — **不推翻**；抽查仍一致。

---

## 对 Agent A / 产品负责人

1. 关闭 **lease 规格**（字段、心跳、权威过期、谁可 takeover）后再合入 takeover 实现。  
2. 实现 R3-01…16 与 NEW 关键行后方可主张对应能力；Live 仅 Linux+Docker。  
3. `claim_token`：禁日志/工具输出；DB 访问控制按平台密钥面同等对待。  
4. 编码阶段修订 `[S]` `reclaim_attempt` 写保护顺序（计划已强制）。

---

## 范围控制

未要求 B4 跨进程 claim、完整 Orphan Scanner、Windows Live、脏盘自动回滚 — **合格**。  
Round2 Critical 未再用非目标回避 — **本轮合格**。
