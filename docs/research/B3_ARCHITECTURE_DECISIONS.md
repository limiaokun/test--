# B3 Architecture Decisions（冻结候选）

> 基线：`0399299` · Agent A · **B3.0 未批准 · 无产品代码**  
> 标签：**设计决策** / **代码现状** / **未验证**

---

## 决策（摘要）

| ID | 类型 | 决策 | 未解决风险 |
| --- | --- | --- | --- |
| D1 | 设计 | Claim 后 provision | 遗留提前 create |
| D2 | 设计·未验证 | 全量项目 I/O→ToolExecutor | 宿主机旁路 |
| D3 | 设计·未验证 | Permit/Reclaim：`BEGIN IMMEDIATE` | 未编码 |
| D4 | 设计·未验证 | Workspace Apply；**operation≠workspace 状态**；V1=dirty 隔离不回滚；**与 ToolExecutor 共享写协调**；不改 B2 Policy/Patch | dirty 运维 |
| D5 | 设计 vs 现状 | Dispatcher **owner+fence_token**；Outbox **条件更新**；检查≠原子 enqueue；迟到 job 靠 delivery_id + `PENDING→CLAIMED`；**≠** B4 跨进程 claim；**无**跨 SQLite/File Queue 原子事务 | 窗口竞态 |
| D6 | 设计·未验证 | Provision create fencing + labels 孤儿 | create 延迟 |
| D7 | 设计·未验证 | 1a 门禁无真工具；1b 可信固定 start→…→armed；**Baseline 前禁用户项目代码** | 镜像 ENTRYPOINT 绕过 |
| D8 | 设计 | STOP_FAILED→Assignment FAILED | 人工清理 |
| D9 | 设计 | LLM 宿主机；network=none | 外网另策 |
| D10 | 设计 | 真隔离仅 Linux+Docker 签收 | — |
| D11 | 设计·未验证 | `PENDING→CLAIMED` 唯一 Runtime | 未实现 |
| D12 | 设计·未验证 | 同 delivery_id 多 Job → canonical | 未实现 |
| D13 | 设计 | SQLite V1 单库边界 | 部署误用 |
| D14 | 设计 | **强制单 Dispatcher**（DB owner+token）；Limitations A9 历史「倾向」已被本决策取代（记录保留） | 未编码 |

---

## 代码现状（可核对）

- SQLite 平台 DB；无 start 边界门禁、无 Workspace↔Agent 写互斥、无 Dispatcher Outbox 条件写实现。  
- file queue 进程内去重；设计 ≠ 已验证。

---

## 本轮最终补充 → 修改位置

| 问题 | 修改位置 | 结果 |
| --- | --- | --- |
| 1. Docker start 项目代码边界 | Review §2.5；D7；Plan §2；Test T-BASE-03/04；Limitations F36 | **已解决**（文档） |
| 2. Apply ↔ ToolExecutor Workspace 写互斥 | Review §4.3.1；D4；Test T-APL-08/09；Limitations F37 | **已解决**（文档） |
| 3. Dispatcher 检查与 enqueue 竞态 | Review §3.1.1；D5；Test T-DSP-03；Limitations F38 | **已解决**（文档） |
| 4. operation 关闭 ≠ Workspace 解锁 | Review §4.3；修订 T-APL-02；Limitations F39 | **已解决**（文档） |
| A9 被强制单 Dispatcher 取代 | Limitations A9 旁注；D14 | **已注明**（不删历史） |

---

## 仍未解决风险（未验证）

1. 镜像/运行时绕过「固定启动命令」禁用 ENTRYPOINT — **未用真镜像证明**。  
2. Apply↔Agent 写互斥端到端 — **未实现**；测试须真实状态/写入，非仅 Mock。  
3. enqueue 窗口内迟到 job — 依赖幂等+CLAIMED；**无跨 Queue 原子事务**。  
4. dirty 解除运维流程 — **仅设计**。  
5. B4 文件 Queue 跨进程 claim — **不在范围**。  
6. SQLite 多进程压测 — **未做**。

---

## 约束

- 本轮无产品/迁移/测试实现；不启动 B3.0；不改 B1/B2/B4 结论。  
- Mock ≠ 真实 Docker；设计 ≠ 已验证。
