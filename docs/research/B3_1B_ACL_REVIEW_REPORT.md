# B3.1b — ACL 决策表独立复核报告（Agent B）

> 角色：Agent B（Independent QA / Architecture Reviewer）  
> 日期：2026-12-06  
> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 审查对象：[`B3_1B_ACL_DECISION_TABLE.md`](./B3_1B_ACL_DECISION_TABLE.md)  
> 输入 SHA256：`C4C45B07334C067BE149F15D68569C213F0DEE960AF2EE5FE785C8BDB0AE7E27`  
> 状态声明：`C1_ACL_DECISION_READY_FOR_REVIEW`  
> **范围：** 仅 ACL 设计文档 · **不是** Credential / Broker 实现验收 · 产品代码 0 · 测试 NOT_RUN

---

## 总体意见

**条件 #3：CONDITIONAL（不关闭）。**  
**C1 总体：保持 `C1_CONDITIONAL`。**

方向正确：三元身份、操作级 Capability、严谨布尔 `authorize_*`、归属链、撤销权威源、Scanner/Scheduler/Reclaim 权限分离、ACL≠Lease——相对前版有实质性进步。上一轮四项设计缺口（C4 自比较、宽角色、`authorize_takeover` 返回值、归属链）在文档层可判为**已解决**。

但强制复核的三项边界**均未钉死**，另有 `authorize_*` 与「必须使用权威视图」自相矛盾。故**不批准关闭 C1 条件 #3**，亦不 REJECT 整表推倒重来。

---

## A. 上轮四项修复（独立确认）

| 上轮问题 | 本版依据 | Agent B |
| --- | --- | --- |
| C4 身份自比较 | §1 三元等式 + 独立 runtime 断言 | **设计关闭** |
| 角色权限过宽 | §5 Capability；roles 仅签发展开 | **设计关闭** |
| `authorize_takeover` 不严谨 | §6 明确布尔 + 权威 `attempt_id` | **设计关闭**（函数体仍有重载问题，见 B.1） |
| 资源归属链不足 | §3.2 Tenant→…→Attempt | **基本关闭**（禁用/可选 Assignment 见 B.2） |

---

## B. 强制三项（用户指定）

### B.1 授权一致性快照 — **未关闭（Medium · 阻断关闭 #3）**

**事实：**

```text
may_operate_attempt → load_attempt_authorized_view(attempt_id)
                   → may_operate_execution(auth, view.execution_id)
                      → load_execution_authorized_view(execution_id)  # 再次查库
```

`authorize_same_execution(auth, execution_view)` 已持有视图，却调用  
`may_operate_execution(auth, execution_view.execution_id)` → **丢弃视图再查**。  
`authorize_takeover(auth, attempt_view)` 已持有视图，却用 `attempt_id` 再走 `may_operate_attempt` → **再查一遍链**。

这与 §3.2「所有 authorize_* 参数必须是权威视图」**字面冲突**，并打开：

1. 两次加载之间归属/禁用状态漂移；  
2. 授权判断与后续敏感写操作若不在同一事务/快照，易出现「ACL 基于旧视图、写基于新行」或反向。

**要求（关闭 #3 前必须写入 ACL 表）：**

- 引入 `may_operate_execution_view(auth, exe_view)` / `may_operate_attempt_view(auth, attempt_view)`，**禁止**在已持有视图时按 ID 重载。  
- 写明：资源加载 + ACL 判定处于同一权威 DB 快照或写事务边界；敏感写路径在 CAS/状态机步骤前如何复验（或明确「同事务视图一次加载、后续仅用该快照 + 行版本/epoch」）。

### B.2 Assignment / Execution 禁用与可选关联 — **未关闭（Medium · 阻断关闭 #3）**

**事实（§3.1–3.2）：**

| 层级 | 禁用检查 |
| --- | --- |
| Tenant | 有（`ten.disabled`） |
| Project | 有（`proj.disabled`） |
| Assignment | **无**（仅存在性 + tenant/project 一致） |
| Execution | **无** disabled /「不允许执行」状态定义 |

`assignment_id?` 允许为空，但**未**定义：合法来源、无 Assignment 时的授权规则、是否所有 Agent Execution 必须挂 Assignment。

§3.2 文案「缺失 / 禁用 → DENY」易被读成「全层级已检禁用」——与伪代码不符。

**要求：**

- 显式：`Assignment.disabled` / `Execution` 不可用状态 → DENY；**或**声明基线模型无该字段并写入「V1 不检查」清单，禁止笼统声称全层级禁用检查。  
- 钉死 `assignment_id`：必需 **或** 枚举 NULL 合法来源 + 对应 ACL 规则。

### B.3 ACL-11 vs Capability 模型 — **未关闭（Low–Medium · 阻断关闭 #3）**

**事实：**

- §4.1 / §5.2：运行时**只认** `capabilities`；`roles` 为可选标签，签发时展开。  
- `has_capability`：未知 Capability → false（正确）。  
- ACL-11 文案：「**无效角色** / 未知 Capability → DENY」。  
- 矩阵旁注侧重「未知 cap → false」，与 ACL-11「无效角色」并置不一致。

若运行时因「无效角色」DENY，等于把 roles 重新变成授权表面；若忽略 roles，则 ACL-11「无效角色」条目错误。

**要求（建议采纳用户第三种）：**

- **签发：** 非法角色标签 → 拒签。  
- **运行时：** 忽略 roles；仅 `capabilities`；未知/缺失 Capability → DENY。  
- 拆分测试：ACL-11a 未知 Capability；ACL-11b 签发侧非法角色（或移出运行时矩阵）。

---

## C. 清单独立确认

| 检查项 | 结果 |
| --- | --- |
| Runtime Identity 独立可信断言 | **通过（契约）** — §1.1；非 Credential 字段自比 |
| Credential Revocation 禁旧缓存放行 | **通过（契约）** — C3 + ACL-10 |
| 未知/缺失 Capability 默认拒绝 | **通过** — `has_capability`；与 ACL-11 角色措辞冲突见 B.3 |
| Scanner 仅 `attempt.read` | **通过** — §5.2 / ACL-07 |
| Scheduler 可 reclaim 准入、不可 Tool | **通过** — §5.2 / ACL-08 |
| Reclaim Operator 无普通 Tool | **通过** — §5.2 |
| Broker 仍须 Claim/Reclaim fencing | **通过（交叉引用）** — §5.3 额外列；非本表实现验收 |
| 资源一致性单快照 | **未通过** — B.1 |
| ACL 不绕过 Lease/Permit/Reclaim | **通过（契约）** — §4 / ACL-12 |

---

## D. 非范围声明（Agent B 确认）

本轮**不**验收 Worker Credential 实现、**不**验收 Docker Operation Broker、**不**批准编码、**不**跑 Docker Live、**不**将 NOT_RUN 标 PASS。

---

## E. 结论输入

- 设计方向：**基本认可**  
- 条件 #3：**CONDITIONAL — 保持开放**  
- 关闭 #3 最低补丁：B.1 视图/快照 + B.2 禁用与 Assignment 语义 + B.3 ACL-11 拆分  
- 补丁后再交 Agent B；通过后方可讨论阶段二 Broker/Credential 组件实现
