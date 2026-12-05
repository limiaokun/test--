# B1 Policy 全入口门禁 — 验收归档

## 1. 验收结论

状态：**CONDITIONAL PASS**

验收日期：2026-12-05

版本：0.1.0

验收依据：

- B1 首轮独立测试报告
- B1 续测独立测试报告
- `b1_continue_results.json`
- `tests/test_platform_policy_execution_gate.py`
- `tests/test_b1_policy_independent_qa.py`
- `tests/test_platform_runtime_adapter.py`
- `tests/test_platform_orchestrations.py`

测试结果：

- 回归测试：28 passed
- 续测探针：6/6 PASSED
- 首轮发现的 Retry / Recovery 授权旁路已修复并复验。

## 2. 已关闭问题

| ID | 问题 | 状态 |
| --- | --- | --- |
| CRF-01 | Task Retry 绕过 Policy | CLOSED |
| CRF-02 | Recovery Requeue 绕过 Policy | CLOSED |
| CRF-03 | 无 Plan 平台 HTTP Instance 可执行 | CLOSED |

## 3. 条件接受项

### CRF-07：Pending Queue Job 不自动清理

当前设计：

- 审批撤销后，已入队 Job 可能仍然存在。
- Worker Claim 时重新执行 Policy 校验。
- 授权失效的 Job 被拒绝，不进入 Agent Runtime。

接受条件：

- Worker Claim 再认证必须持续有效。
- 不允许将授权失败的 Job 标记为成功。
- 后续可独立实施 Decision 撤销时的 Pending Job 清理。

### CRF-04：Gate 与 Enqueue 非原子操作

当前设计：

- Gate 负责入队前授权。
- Worker Claim 负责执行前再次授权。
- 尚未实现 Gate 与 Queue Enqueue 的原子事务。

接受条件：

- 不得宣称 Gate 与 Enqueue 已经实现原子性。
- Worker 再认证是当前防止未授权执行的关键安全措施。
- 后续可评估事务化、授权租约及撤销事件处理。

### CRF-05：Tools / Capabilities 未强绑定 Decision

保留为后续安全增强事项。
涉及工具和能力变化时，需要评估是否应触发重新审批。

### CRF-08：经典 CLI / GHA 独立执行

允许没有 Platform Plan 的经典独立 CLI / GHA 执行。

必须明确标记为 independent execution，不得声称经过 Platform Policy 审批。

## 4. 后续开发约束

B2 及后续模块必须遵守：

1. 不得绕过统一 Policy Gate。
2. Agent 执行授权不自动等于 Patch 应用授权。
3. Agent 执行授权不自动等于 Draft PR 发布授权。
4. Queue Worker 必须保留执行前授权复核。
5. 不得删除或放宽 B1 已有负向测试。
6. 后续 B1.2 可以独立解决 Pending Job 清理和更强的授权原子性。

## 5. 最终决定

B1 以 **CONDITIONAL PASS** 归档。

允许进入 B2 Patch / Delivery 安全门禁开发。

本结论不代表 B1 所有架构遗留问题已经解决。
