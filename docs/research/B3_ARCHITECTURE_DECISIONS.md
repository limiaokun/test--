# B3 Architecture Decisions（最终决策记录）

> 基线：`0399299` · 日期：2026-12-05 · Agent A  
> 配套：`B3_ARCHITECTURE_REVIEW.md` 等  
> **未批准编码**

---

## 决策一览

| ID | 决策 | 理由 | 约束 | 未解决风险 |
| --- | --- | --- | --- | --- |
| D1 | Claim 后 Docker provision | 避免 enqueue/撤销泄漏容器 | 入队前禁止 start | 实现偏离遗留 create |
| D2 | 宿主机 Agent+LLM；全量项目操作经 ToolExecutor→容器 | 密钥不出容器；项目 I/O 隔离 | 须拆宿主机备用工具 | Runtime 改造量大；Agent 库若自带 host FS 需封死 |
| D3 | `attempt_generation` 单调 fencing + 杀容器 + 提交 CAS | 单次检查不足以防竞态 | Reclaim 七步；STOP_FAILED | 极端 Docker API 挂起 |
| D4 | Artifact 绑定 execution/attempt/generation；B2 Apply 校验成功 Attempt | 防旧产物进入交付 | 不改 B2 授权语义 | 历史 Artifact 无 generation 需迁移/拒绝 |
| D5 | Outbox 投递 Queue | 消解 E1/E3/E4 非原子 | SQLite 单库 outbox | 跨进程 dispatcher 需租约 |
| D6 | Orphan Scanner：CAS 认领 + 二次 inspect | 防误杀 PROVISIONING | 新鲜 lease 跳过 | 扫描间隔窗口 |
| D7 | 安全基线 inspect 通过前禁止工具 | 禁「先跑后补安全」 | ReadonlyRootfs+白名单挂载 | 某些镜像不兼容只读根 |
| D8 | STOP_FAILED→Assignment FAILED | 不改 B4 字面量 | failure_reason 区分 | 运维清理负担 |
| D9 | LLM 宿主机 + 容器 network=none | 默认可控出网 | 工具无外网 | 需外网工具须另 Attempt/策略 |
| D10 | 真隔离签收仅 Linux+Docker | Windows 诚实 NOT_RUN | Mock≠PASS | Desktop 差异 |

---

## 审查意见响应表

| 审查意见 | 修改文件 | 修改位置 | 处理结果 |
| --- | --- | --- | --- |
| ToolExecutor 扩大到读/写/Shell/测试/构建/Git；禁宿主机文件 API；无备用工具 | `B3_ARCHITECTURE_REVIEW.md` | §0 | **已解决**（文档决策；实现待编码） |
| LLM/Policy/DB/Queue 留宿主机 | 同上 §0 | **已解决** |
| generation 字段/生命周期/分配/Reclaim 原子失效 | Review §2；Decisions D3 | **已解决**（文档） |
| 工具与 Reclaim 同步；飞行中命令靠杀容器；旧结果/Artifact/B4 拒绝 | Review §2.3、§3 | **已解决**（文档）；注明不仅靠单次检查 | **已解决** |
| Artifact 绑 execution/attempt/generation；旧/STOP_FAILED 不进交付；B2 Apply 校验 | Review §3；Test 补充 | **已解决**（文档）；B2 授权语义不变 | **已解决** |
| Orphan Scanner 并发：lease、PROVISIONING、标签、二次校验、Audit、重启中间态 | Review §4 | **已解决**（文档） |
| 安全基线：只读根、tmpfs、白名单挂载、inspect；失败禁工具 | Review §5；Plan B3.1 | **已解决**（文档） |
| E1/E3/E4 Outbox；重复投递/崩溃/丢 Job/未 Claim | Review §6；Decisions D5 | **已解决**（文档选 Outbox） |
| STOP_FAILED→B4 映射不改状态机字面量 | Review §6.2 | **已解决** |
| 补充测试项（ToolExecutor 全量、绕过、Reclaim 并发、旧 Artifact Apply、Scanner×Provision、Outbox、STOP_FAILED→B4） | `B3_TEST_PLAN.md` | **已解决**（计划层） |
| 真实容器 Linux+Docker | Test / Limitations | **已解决**（要求） |
| 现有 Runtime 是否已支持全量 ToolExecutor | Review §0.2 | **部分解决**：明确**未**支持并列出改造；实现未做 | **部分解决** |
| gVisor/绝对隔离 | Limitations | **不适用于 V1**（共享内核已知限制） |
| 修改 B1/B2/B4 验收结论 | — | **不适用于 V1** / **禁止** |
| 提前 B3.0 编码 | — | **未解决**（刻意：等待批准） |

---

## 未解决问题（编码前可接受）

1. Outbox dispatcher 与多 Worker 的精确租约实现细节（V1 可用单进程 dispatcher）。  
2. 历史 Artifact 无 generation 列的迁移策略（编码时：缺字段则拒绝 Apply）。  
3. 只读根与个别工具写 `/var` 的兼容清单（需镜像侧验证）。

---

## 约束重申

- 不改产品代码直至批准。  
- 不改 B1/B2/B4 既有验收结论。  
- Mock ≠ 真实 Docker 证据。  
- Known Limitations 只追加不删。
