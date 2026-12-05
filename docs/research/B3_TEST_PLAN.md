# B3 Docker Sandbox — 测试计划（冻结候选）

> 基线：`0399299` · **设计阶段 · 未执行** · 真隔离仅 Linux+Docker

---

## 1. 必覆盖场景

| ID | 场景 | 断言要点 |
| --- | --- | --- |
| T-REC-01 | Reclaim × ToolExecutor | 新 acquire 失败；旧代提交失败 |
| T-REC-02 | Reclaim 时长命令 | kill；ops 中断；无成功 Artifact |
| T-PER-01 | Permit 原子性 | 同事务 `BEGIN IMMEDIATE` |
| T-PER-02 | 遗留 tool_ops | 清理或 STOP_FAILED+禁写 |
| T-PER-03 | SQLite Acquire × Reclaim 并发 | 至多一方成功 |
| T-KILL-01 | Kill 失败 → STOP_FAILED | Assignment FAILED；禁写 |
| T-PRV-01 | 两 Worker 争抢 Provision Lease | 仅一 owner |
| T-PRV-02 | Lease 过期 × create 延迟 | 不写 container_id/armed；尝试清容器 |
| T-PRV-03 | Scanner × create 返回交错 | 失租不推进；孤儿或 STOP_FAILED |
| T-SCN-01 | Scanner × 有效 Provision | 不可认领 |
| T-SCN-02 | 续租 × scanner_claim | 续租失败 |
| T-OUT-01 | Outbox 重复投递 | 无第二执行意图 |
| T-OUT-02 | Dispatcher 崩溃 | 重投幂等 |
| T-DSP-01 | 单 Dispatcher 重复启动 | 第二实例不发送 |
| T-DSP-02 | A 失租、B 新 token、A 再投递 | A 不覆盖 Outbox；无第二 Runtime |
| T-DSP-03 | **A 检查成功后暂停 → B 新 token → A 恢复 enqueue** | 迟到投递边界：Outbox 条件写失败或 job 幂等；**无第二 Runtime**；**不**宣称跨 Queue 原子事务 |
| T-QUE-01 | Queue 持久化幂等（目标） | 禁仅内存 |
| T-QUE-02 | Job 丢失真恢复 | 与 Attempt 状态一致 |
| T-QUE-03 | 三类区分 | 重复/丢失/已完成 |
| T-QUE-04 | 同 Attempt 重复 Job Claim | 一次 CLAIMED；失败不启 Runtime |
| T-ART-01 | 旧 Artifact → Apply | 拒绝；B2 语义不变 |
| T-ART-02 | Apply × Attempt 失效 | 不落地 |
| T-APL-01 | Apply Lease 持有中 | 交付代不被替代 |
| T-APL-02 | **失败关闭 operation** | operation→FAILED/关闭；**workspace 保持 DIRTY/隔离**；**不得**因此恢复可写 |
| T-APL-03 | Apply 进程崩溃 | 过期≠自动新开写 |
| T-APL-04 | 两 Execution 并发 Apply 同 Workspace | 仅一写权 |
| T-APL-05 | Lease 过期旧 Worker 仍运行 | 新 Apply 拒至失写确认 |
| T-APL-06 | Apply 部分修改后崩溃 | dirty；禁新 Apply/Agent 写 |
| T-APL-07 | 多文件部分修改后崩溃 | dirty；无自动回滚；明确恢复后解除 |
| T-APL-08 | **Agent ToolExecutor 写入中 Apply 争抢** | Apply 不得直接开始；**真实** `workspace.status`/写结果断言（禁仅 Mock） |
| T-APL-09 | **Apply 期间 Agent ToolExecutor 尝试写入** | Agent 写被拒；Workspace 仍 APPLYING/DIRTY 规则成立；**真实写入结果** |
| T-BYP-01 | 宿主机文件 API 绕过 | 失败或被禁 |
| T-IO-01 | 全量 I/O→ToolExecutor | 清单审计 |
| T-BASE-01 | baseline 前禁工具 | tools_armed=false |
| T-BASE-02 | Baseline 在 start 后、首工具前 | 顺序正确 |
| T-BASE-03 | **启动命令试图修改 Workspace** | 可信固定 start；启动阶段**无**用户项目写操作落地 |
| T-BASE-04 | **Baseline 通过前无项目工具执行** | 无 Shell/测试/构建/文件工具调用 |
| T-ORPH-01 | Scanner 二次校验失败 | 释放 claim |
| T-ORPH-02 | labels 发现迟到孤儿 | 清理或隔离 |
| T-RST-01 | 服务重启 | 有效 lease 保留；审计可追 |
| T-SQL-01 | 部署边界 | 单库；拒多 sqlite 互斥假设 |

---

## 2. 分层

- **单元**：CAS、token、operation≠workspace、写互斥状态机。  
- **集成**：须含**真实状态转换与写入结果**（T-APL-08/09）；Mock 编排 ≠ DOCKER_PASS。  
- **真 Docker（Linux CI）**：T-BASE-03/04、T-PRV-* 子集；Windows NOT_RUN。  
- **回归**：B1、B2（授权不变）、B4、Validation Center。

---

## 3. 签收

通过前 = **未验证**。不因 Dispatcher fencing 宣称 B4 跨进程 claim 或跨 SQLite/File Queue 原子事务已解决。
