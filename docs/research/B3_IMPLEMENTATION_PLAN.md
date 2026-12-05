# B3 Docker Sandbox — 实现计划（冻结候选）

> 基线：`0399299` · **B3.0 已批准并实施中（仅 foundation）** · 见 Decisions

---

## 1. 目标（冻结）

Claim 后 Docker；**可信固定 start、Baseline 前禁用户项目代码**；ToolExecutor 全量项目 I/O；SQLite 单库+IMMEDIATE；Provision create fencing；**强制单 Dispatcher**（owner+token；Outbox 条件写）；`PENDING→CLAIMED`；Artifact 三元组；Workspace **operation 与 dirty 分离** + **与 Agent 写互斥**（V1 隔离不回滚）；Baseline→`tools_armed`；STOP_FAILED→Assignment FAILED。

---

## 2. 分期

| 阶段 | 内容 | 真工具？ |
| --- | --- | --- |
| **B3.0** | schema：leases、tool_ops、outbox、dispatcher token、**workspace.status + apply_operation.status**、agent 写标记；接口与部署边界文档；**无**真工具 | 否 |
| **B3.1a** | Fencing；Artifact；Apply 有效性；**双状态+Apply/Agent 写互斥**；Baseline Inspector/门禁/测试；Dispatcher token+Outbox 条件写单测——**不开放**真工具 | **否** |
| **B3.1b** | `Claim → 可信固定 create/start → post-check → inspect → Baseline → tools_armed → 首 ToolExecutor`；禁用户 ENTRYPOINT/CMD | **是**（armed 后） |
| **B3.2** | allow_local 穷尽；digest/user | — |
| **B3.3** | Scanner/labels 孤儿；dirty 明确恢复；STOP_FAILED 运维 | — |
| **B3.4** | Linux+Docker CI；Windows NOT_RUN；B1/B2/B4 回归 | 签收 |

**禁止：** 无 1a 开放真工具；失败关 operation 却解锁 Workspace；仅 Mock 断言通过互斥测试；宣称 Dispatcher 与 File Queue 原子事务。

---

## 3. 预计触及（批准后）

sandbox create/start 配置、ToolExecutor、dispatcher、db/store、B2 apply 钩子（**不改** Policy/Patch）、tests/test_b3_*（含真实状态/写入断言）。

---

## 4. 确认门

最终架构审查通过 → 才允许 B3.0。**本轮不启动。**
