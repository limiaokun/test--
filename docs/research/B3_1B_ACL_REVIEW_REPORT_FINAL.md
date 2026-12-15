# B3.1b — ACL 最后一轮独立复核报告（C1 条件 #3 · Agent B）

> 角色：Agent B（Independent QA / Architecture Reviewer）  
> 日期：2026-12-06  
> 对照：上一轮 [`B3_1B_ACL_REVIEW_REPORT.md`](./B3_1B_ACL_REVIEW_REPORT.md) 的 **B.1 / B.2 / B.3**  
> 复核对象：[`B3_1B_ACL_DECISION_TABLE.md`](./B3_1B_ACL_DECISION_TABLE.md)（Agent A 定向修订）  
> **范围：** 仅 ACL 设计文档 · **不**验收 Broker/Credential 实现 · **不**改产品代码 · **不**替 Agent A 修文档

---

## 0. 基线与哈希

| 项 | 值 |
| --- | --- |
| Git HEAD | `86164a0d96ee7a4e731bad5d0e0654eeb0288b94` |
| 工作区 | `main` ahead 18；ACL/B3.1b 研究文档多为 **未提交** |
| ACL 主文档 SHA256 | `5AAAB40AB8C11CFC76FE2786BE8177FEBD79DA21EDE548D230E4154C5F0B9EC0` |

### 配套文档 SHA256（本轮工作区文件）

| SHA256 | 文件 |
| --- | --- |
| `BA24C9EE66DB35490E192A55AADCA0F9122F639376854F4135DBF0E88B68B83B` | `B3_1B_WORKER_LEASE_SPEC.md` |
| `9349B291CB3DF41501F046F676EDA8E0C796E836C573D26F90687E647A8F32D5` | `B3_1B_SECURITY_TEST_MATRIX.md` |
| `31E28A30439A0B733B939ED49CC4D3BEBB2752C5E7F4E2240C14A5BEE98C157C` | `B3_1B_IMPLEMENTATION_PLAN.md` |
| `267D7DFA0246AF0578C4B48ECB9EFAA0D43CA0A50F38F22B1907F94156947984` | `B3_1B_DEPENDENCY_MAP.md` |
| `F68A5DAE1A642B1D2A7578F8E221FF1A774E1C06B2091912B3D406DA17EA50A0` | `B3_1B_ACL_REVIEW_REPORT.md`（上轮 Agent B） |
| `CB3035C813C880C0394614EC9F4632EF50F469A88E239022F65190F59821BBED` | `B3_1B_ACL_DECISION.md`（上轮 Agent B） |

证据：`[D]` 设计文档 · `[S]` 基线 Schema/源码 @86164a0 · `[P]` 计划测试 NOT_RUN · `[U]` 实现未验证

---

## 1. 总体结论

# **CONDITIONAL**

**不建议关闭 C1 条件 #3。**

| 项 | 结论 |
| --- | --- |
| B.1 一致性快照 | **设计关闭** |
| B.2 Assignment / Execution / Schema | **未完全关闭**（状态枚举与授权接线） |
| B.3 ACL-11 / Capability | **设计关闭** |
| ACL 设计方向 | 仍基本认可；非 REJECTED |
| C1 总体 | 保持 **`C1_CONDITIONAL`** |
| Broker / Credential 编码 | **不批准** |
| takeover / Reclaim 安装合入 | **不批准** |

---

## 2. B.1 — 授权一致性快照：**设计关闭**

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| `may_operate_execution_view` | **有** | ACL §4.1 |
| `may_operate_attempt_view` | **有** | ACL §4.1；经 `as_execution_view()`，禁按 ID 重载 |
| 持视图禁止按 ID 重载 | **有** | §4.1 末禁令 |
| `authorize_same_execution` 用传入视图 | **有** | `return may_operate_execution_view(auth, execution_view)` |
| `authorize_takeover` 用传入视图 | **有** | `may_operate_attempt_view(auth, attempt_view)` |
| 读判定事务/快照边界 | **有** | §4.2 |
| 敏感写同事务 + CAS | **有** | §4.3：`BEGIN IMMEDIATE` + load view + authorize + `updated_at`/epoch CAS |

未再发现「持视图后按 ID 二次 `load_*`」的授权函数定义。

**交叉引用残留（Low，不重开 B.1）：** Lease Spec renew 仍写 `authorize_same_execution(auth, row)`；Reclaim Spec 写 `authorize_takeover(auth, row)`；Plan §3.5 写 `authorize_same_execution(auth, att)`。与 ACL 权威类型（View）不一致，但 Lease §8.6 已声明 **以 ACL 表为准**，且 ACL §4.3 写路径正确。编码必须以 ACL §4.3 为准，不得照抄旧伪代码参数类型。

---

## 3. B.2 — Assignment / Execution / Schema：**未完全关闭**

### 3.1 Schema 核对 — **通过**

对照 `[S]` `issue_fix_bot/platform/db.py` @86164a0：

| 文档声称 | Schema 事实 | 判定 |
| --- | --- | --- |
| Tenant 无 `disabled` | `tenants` 仅 id/slug/name/created_at | **相符** → V1 不检查合理 |
| Project `archived` | `archived INTEGER NOT NULL DEFAULT 0` | **相符** |
| Assignment 无 disabled；有 `status` | `orchestration_assignments` 无 disabled | **相符** |
| Execution 无 disabled / 无 `project_id` 列 | `agent_executions` 确认 | **相符** |
| `assignment_id` 可空 + ON DELETE SET NULL | 确认 | **相符** → 方案 B 有依据 |
| Instance `project_id` 可空 | `REFERENCES … ON DELETE SET NULL` | **相符** |

§7「V1 不检查清单」与伪代码一致；**未**假装检查不存在的 disabled 列。

### 3.2 `assignment_id` NULL 语义 — **设计关闭**

合法来源、NULL 时经 `agent_instances.project_id`、禁止跳过 Tenant/Project、非 NULL 时经 Assignment→Run→Project——§2.1 / §3.1 完整。矩阵 ACL-14 对齐。

### 3.3 Execution 状态 / 禁用接线 — **未关闭（Medium）**

**缺陷 A — 枚举与基线不对齐**

ACL §3.2：

```text
EXECUTION_MUTATE_DENY_STATUS = { 'SUCCEEDED', 'FAILED', 'CANCELLED', 'STOPPED' }
# KNOWN_EXECUTION_STATUSES 未定义
# 未知 status → DENY
```

`[S]` `store.py` / `execution_control.py`：终态含 **`TIMED_OUT`**；活跃含 `QUEUED`/`RUNNING`/`ALLOCATED`/`PROVISIONING`。  
**未见** `agent_executions.status = 'STOPPED'` 作为标准 Execution 终态。

→ `TIMED_OUT` 若被列入「已知」却不在 DENY 集 → 可变路径 ACL 可能放行已结束 Execution。  
→ `STOPPED` 无 Schema/业务依据（口头枚举）。  
→ `KNOWN_EXECUTION_STATUSES` **未钉死**，与任务书「禁止无 Schema 依据的字段设计」同质问题（状态集合）。

**缺陷 B — 规则未接到授权函数（文档内自相矛盾）**

§3.2 声称终态「不允许再对该 Execution 做 **claim/reclaim/tool ACL** 放行」，但：

| 函数 | 是否调用 `execution_mutate_forbidden*` |
| --- | --- |
| `may_operate_execution_view` | **否** |
| `authorize_same_execution` | **否** |
| `authorize_takeover` | **是** |
| `authorize_reclaim_execute` | **否** |

→ claim/tool 与 reclaim.execute 的 ACL 入口**未**落实 §3.2 终态拒绝；仅 takeover 做了。属 ACL 表**内部不一致**，足以阻止关闭 #3。

Assignment.status 细粒度标为 V1 不检查（§7）——可接受，已显式。

---

## 4. B.3 — ACL-11 / Capability：**设计关闭**

| 检查项 | 结果 |
| --- | --- |
| 非法角色签发拒绝 | **是** §5.1 / ACL-11b |
| 运行时只认 capabilities | **是** §5.2 |
| roles 影响运行时授权 | **禁止**；不读取 roles |
| 未知/缺失 Capability DENY | **是** `has_capability` / ACL-11a |
| ACL-11a / 11b 拆分 | **是** §6 |
| 矩阵一致 | **是** Matrix ACL-11a/11b；无残留「无效角色」旧 ACL-11 |

Capability 默认展开表以「保持前版」引用，未再内联——**Low** 可读性债；Lease §8.6 仍保留 scanner/scheduler/worker 边界，矩阵 ACL-07/08 仍在。不重开 B.3。

---

## 5. 全文交叉引用

| 检查 | 结果 |
| --- | --- |
| ACL 表内部 | **有矛盾**：§3.2 终态 vs §4.1/§6 未接线（见上） |
| Lease Spec | §8.6 指向新 ACL；伪代码参数类型旧（Low） |
| Plan / Dependency Map | Dep 已写 `*_view`；Plan 一处仍 `authorize_same_execution(auth, att)` |
| Security Test Matrix | ACL-11a/11b/13–15 已对齐；无旧 ACL-11 |
| 其他 C1 条件 1/2/4/5 | **未被本 ACL 修订关闭或放宽** |
| 冻结 Known Limitations | 工作区 `B3_KNOWN_LIMITATIONS.md` 有 **大量未提交修改**（+112/−14）——**超出本 ACL 复核批准范围**；记流程风险，**不**计入 B.1–B.3 设计分，亦**不**视为产品已授权改冻结正文 |

---

## 6. 已关闭 / 未关闭

### 已关闭（设计层）

- B.1 视图函数与写路径同事务+CAS  
- B.2 Schema 核对、disabled 诚实清单、`assignment_id` 方案 B  
- B.3 签发/运行时分工与 ACL-11a/11b  
- 上轮四项（三元身份、Capability、authorize 布尔、归属链）保持不回退  

### 未关闭

| ID | 问题 | 严重程度 | 阻断关闭 #3 |
| --- | --- | --- | --- |
| ACL-R2-01 | `EXECUTION_MUTATE_DENY_STATUS` 缺 `TIMED_OUT`、含无依据 `STOPPED`；`KNOWN_EXECUTION_STATUSES` 未定义 | **Medium** | **是** |
| ACL-R2-02 | §3.2 终态拒绝未接入 `may_operate_*_view` / `authorize_same_execution` / `authorize_reclaim_execute` | **Medium** | **是** |
| ACL-R2-03 | Lease/Reclaim/Plan 伪代码仍传 raw row | Low | 否（ACL 权威） |
| ACL-R2-04 | Capability 矩阵未内联 | Low | 否 |
| PROC-01 | 工作区改动冻结 Known Limitations | Process | 否（#3）；须产品负责人另决 |

---

## 7. 明确区分

| 层 | 状态 |
| --- | --- |
| 设计层（本轮 ACL） | B.1/B.3 通过；B.2 残留 → **CONDITIONAL** |
| 实现层 | **未验证** · 产品代码 0 |
| 测试 | **全部 NOT_RUN** · 不得标 PASS |
| 不在范围 | Broker/Credential 实现验收；C1 总体 CLOSED；takeover 合入批准 |

---

## 8. 对其他 C1 条件的影响

无。条件 1（Broker）、2（Credential）、4（install WHERE）、5（L-L PASS）仍按其原清单开放。  
即使本轮日后 APPROVED 关闭 #3，**也不**授权阶段二编码或 takeover 合入。

---

## 9. 关闭条件 #3 的最低补丁（交 Agent A）

1. 按 `[S]` 钉死 `KNOWN_EXECUTION_STATUSES` 与 mutate DENY 集（至少含 `TIMED_OUT`；删除或证明 `STOPPED`）。  
2. 在 `may_operate_execution_view`（或所有 mutate 类 `authorize_*`）统一执行 `execution_mutate_forbidden`；只读 `attempt.read` 例外保持 §3.2。  
3. （建议）Lease/Reclaim/Plan 伪代码改为传入 `*_view`，避免实现照抄。

补丁后可再交 Agent B；通过后方可建议产品负责人关闭条件 #3。

---

## 10. 决策边界（重申）

本报告 **CONDITIONAL** = **不建议关闭 C1 条件 #3**。  
≠ C1_CLOSED · ≠ Broker/Credential 编码批准 · ≠ takeover 合入 · ≠ B3.1b 完整开发批准。

Agent B 停止；等待产品负责人。
