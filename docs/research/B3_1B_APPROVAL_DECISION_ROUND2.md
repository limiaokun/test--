# B3.1b 实施计划 — 第二轮审批决定（Agent B）

> 日期：2026-12-06  
> 审查基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 前次审批：**REJECTED**（`B3_1B_APPROVAL_DECISION.md`）  
> 本轮输入：`PLAN_REVISION_READY_FOR_REVIEW`  
> 配套：[`B3_1B_PLAN_REVIEW_ROUND2.md`](./B3_1B_PLAN_REVIEW_ROUND2.md) · [`B3_1B_SECURITY_GAP_MATRIX_ROUND2.md`](./B3_1B_SECURITY_GAP_MATRIX_ROUND2.md)

---

## 最终审批结论

# **REJECTED**

**不允许**按当前修订计划开始 B3.1b 产品编码或真实 Docker 生命周期实现。

**不因**文档增补、GAP 表勾销标记、或前次部分缺口已改善而自动升级为 CONDITIONAL APPROVAL / APPROVED。

Agent B **不**批准 Agent A 开始编码。是否允许编码由**产品负责人**在收到本结论后另行决定；本文件结论为独立技术复审结果。

---

## 审批依据（本轮仍阻断）

### 1. Critical — Worker fencing 缺失（R1 / GAP-C4）

修订规定 `attempt_generation` **同行不可变**，Reclaim/恢复可重绑同一 `container_id`。  
ToolExecutor / `acquire_permit` 仅校验 attempt、generation、container、armed、RUNNING（Plan §7.1；基线 `[S]` `permit.acquire_permit` **不**读 `claim_owner`）。

**后果：** 失权旧 Worker 持原 request，在 Attempt 仍 RUNNING 且 tools_armed=1 时可继续获准 **新的** Docker exec。  
停止确认只覆盖「旧进程」，不覆盖「旧 Worker 身份」。  
**无** claim_token / claim_epoch / 同事务 owner 校验 → 安全边界未闭环。

### 2. Critical — Attempt 恢复状态机与 `claim_attempt` 能力矛盾（R2 / GAP-A2）

Plan §2.5：崩溃恢复对已有 CLAIMED/RUNNING 行 `return existing` 后调用 `claim_attempt`。  
基线 `[S]` `b3/claim.py`：**仅** `PENDING→CLAIMED`。

**后果：** 按字面伪代码，合法恢复恒 `FAIL_CLOSED`；若实现时绕过 Claim，则重新打开双 Worker / 无主接管。  
FAILED / RECLAIMING / 接管 vs 新 generation 等逐态规则未写清；`REUSE_OR_SKIP_POLICY` 为空。  
**不得**根据函数名推断已支持接管。

### 3. High — Container 恢复将 API 失败与空结果混同风险（R4 / GAP-B3）

`recover_container` 在 `candidates==0` 时 `NEED_CREATE`，未强制「Docker API error/timeout → UNSAFE」。违背「不得把未知当 NotFound」。

### 4. High — Baseline 关键属性仍缺（R5 / GAP-F4）

Namespace、DeviceRequests、Sysctls、资源批准范围、no-new-privileges 精确真值、Seccomp 批准 profile 未进入必检闭环。

### 5. 已改善但不构成批准理由

方案 B Workspace、终态 stop≫SUCCEEDED、create Name/labels、超时持锁、Host I/O、Inspect 主表、NEW-01..18 计划行 —— **承认实质进步**，在 R1/R2 关闭前仍不足以降级为 CONDITIONAL APPROVAL（规则：不得存在未控制 Critical）。

---

## 本轮明确关闭（设计层，待编码后验收）

| 前次条件 | Round2 |
| --- | --- |
| Attempt↔Queue ER / delivery UNIQUE | 设计关闭（GAP-A1） |
| create/bind Name+labels 核心路径 | 大体关闭（GAP-B1/B2） |
| 确认停止 ≫ 新 Writer / SUCCEEDED（进程侧） | 设计关闭（GAP-C2/E1/D2） |
| Workspace 方案 B | 关闭（GAP-D1） |
| Host I/O / Artifact RO | 关闭（GAP-G*） |
| 测试矩阵 Critical 场景行（计划） | 大体关闭（GAP-T1）；执行仍 NOT_RUN |

真实 Docker Live：**本轮 NOT_RUN**；无 DOCKER_PASS。

---

## 修订后再审最低门槛

关闭下列项后方可申请 Round3（仍可能仅为 CONDITIONAL APPROVAL）：

1. Worker fencing 身份（token/epoch/owner）进入 ToolExecutor 与 Permit **同事务**；失权后旧 request 拒新 Tool；有测试。  
2. 全状态恢复/接管/禁重启表；`resume`/`takeover` CAS 与今日 `claim_attempt` 职责分离；与伪代码一致。  
3. `recover_container` API 失败语义 ≠ 空列表。  
4. Inspect 补 Namespace / DeviceRequests / Sysctls / 限额范围 / nnp·seccomp 精确性，或写入冻结 Limitations 并默认 DENY。  
5. inflight+acquire+insert 原子性写明并进矩阵。

---

## 允许的下一步

1. **Agent A：** 仅修订计划/配套文档（**禁止**改产品代码、禁真 Docker 实现）。  
2. **Agent B：** Round3 复审；仅当 Critical 清零后可给 CONDITIONAL APPROVAL 或 APPROVED。  
3. **产品负责人：** 在 Agent B 非 REJECTED 之前，**不批准** B3.1b 编码。

---

## 冻结记录

| 项 | 值 |
| --- | --- |
| 基线 SHA | `86164a0d96ee7a4e731bad5d0e0654eeb0288b94` |
| B3.1a | CONDITIONAL PASS（基础设施） |
| Round1 | REJECTED |
| Round2 | **REJECTED** |
| 产品代码本轮 | 未修改 |
| Docker Live 本轮 | 未执行 |
