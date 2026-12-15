# B3.1b 实施计划 — 安全缺口矩阵（Agent B）

> 基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> 对照：Agent A 计划三件套 + 冻结 `B3_KNOWN_LIMITATIONS.md` + 工作区源码  
> **必须在 B3.1b 解决** = 进入编码前计划必须写清且有验收方法；不等于要求本阶段做 B3.3/B4

| ID | 问题 | 当前计划是否覆盖 | 证据 | 严重程度 | 必须在 B3.1b 解决 |
| --- | --- | --- | --- | --- | --- |
| GAP-A1 | `dispatch_attempt_id`≠`execution_attempts.id`；生产路径不创建 Attempt | 否（仅 “ensure row”） | `[S]` `assignment_scheduler` L445+；`runtime_adapter` L349–353；`repository.create_execution_attempt`；Dependency Map §2.1 | **Critical** | **是** |
| GAP-A2 | Job 重复消费 / 重试时 Attempt 复用 vs 升代未定义 | 否 | `[S]` delivery_id 幂等仅 Queue 层；`[U]` Attempt 层 | **Critical** | **是** |
| GAP-A3 | Attempt 创建失败仍可能跑 legacy 执行 | 否 | `[S]` 今日无 claim 门闸；Plan 未规定 fail-closed | **High** | **是** |
| GAP-A4 | `workspace_key`↔物理目录公式未定 | 部分提及 | `[S]` `execution_workspace_path` vs `integration_workspace_root` 不同树 | **High** | **是** |
| GAP-B1 | create 成功、DB bind 前崩溃的容器归属 | 否（推 Orphan/B3.3） | Plan §12；Limitations I-56；无 Name/labels 恢复算法 | **Critical** | **是**（核心路径；完整 Scanner 可后置） |
| GAP-B2 | CAS 失败时是否 stop/remove 刚创建容器 | 未写清 | Plan §3 仅 bind CAS | **High** | **是** |
| GAP-B3 | API 返回丢失导致重复 create | 未写清 | `[U]` | **High** | **是** |
| GAP-C1 | 将 Permit/generation CAS 失败等同旧 Docker exec 已停 | **错误覆盖**（T-1B-14） | Limitations **D-34/C-26**；`permit.reclaim_attempt` 先 DB 后 interrupt；Plan §9 | **Critical** | **是** |
| GAP-C2 | 新 Writer 获权前未强制 confirmed stop | 否 | Plan 未禁止；Limitations 明确未验证 | **Critical** | **是** |
| GAP-C3 | 旧 exec 仍写共享 bind mount 的 live 验收缺失 | 测试矩阵无 | Matrix 无「旧 exec 仍运行」行 | **Critical** | **是** |
| GAP-D1 | Apply 与 Agent Docker 是否同物理 Workspace 未决议 | 警告未决议 | `[S]` 两套 path；Dependency Map §I | **High** | **是** |
| GAP-D2 | Docker exec 全生命周期持有写锁；超时早释锁 | 未写清 | `[S]` `release_permit` 随 tool_op 终态释锁 | **Critical** | **是** |
| GAP-E1 | SUCCEEDED 可能先于 confirmed stop | 语序危险 | Plan §3 `SUCCEEDED → interrupt` | **Critical** | **是** |
| GAP-E2 | STOP_FAILED 禁交付 | **是**（承 1a） | `[S][T]` artifact_gate 仅 SUCCEEDED | — | 保持 |
| GAP-E3 | remove 失败 vs 仍在运行未区分状态机 | 部分 | Plan §9 remove 行偏运维 | **Medium** | **是**（状态机澄清） |
| GAP-F1 | inspect 字段→REQUIRED_CHECKS 映射表缺失 | 部分意图 | `baseline.REQUIRED_CHECKS`；Plan §8 | **High** | **是** |
| GAP-F2 | CPU/Memory/PID、ports、devices 未进必检 | 否/弱 | 审查清单 vs REQUIRED_CHECKS | **High** | **是** |
| GAP-F3 | Mock 冒充 DOCKER_PASS | 矩阵已禁止 | Matrix §0 | — | 保持纪律 |
| GAP-G1 | docker 模式宿主机项目 I/O 入口未穷尽 | 弱 | `[S]` `agent_runner`/`execution_runner`/`index_run_artifacts` | **High** | **是** |
| GAP-G2 | Artifact 宿主机收集与执行锁关系 | 未定义 | Plan 未专节 | **High** | **是** |
| GAP-H1 | tool 超时/取消 ≠ kill exec | 未写清 | Plan H 弱；无测试行 | **High** | **是** |
| GAP-H2 | max_inflight=1 / container 绑定意图 | 是（计划层） | Plan §4.2 | Medium | 实现时验收 |
| GAP-T1 | 测试矩阵缺崩溃恢复/旧 exec/同目录互斥/超时持锁 | 否 | Matrix §1–2 vs 本审查要求 | **Critical** | **是**（补行） |

---

## 汇总

| 严重程度 | 数量（须计划修复） |
| --- | ---: |
| Critical | 9+ |
| High | 8+ |
| Medium | 1+ |

**结论输入：** 存在多项未控制 Critical → 审批 **REJECTED**（见 `B3_1B_APPROVAL_DECISION.md`）。
