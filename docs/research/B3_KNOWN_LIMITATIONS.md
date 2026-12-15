# B3 Docker Sandbox — 已知限制

> **追加不删** · 设计假设 ≠ 已验证能力 · Mock ≠ 真实 Docker  
>  
> **历史冻结基线：** `0399299`（架构冻结窗口；下文 A–D/F 原文多属此期）  
> **最新状态基线：** `86164a0d96ee7a4e731bad5d0e0654eeb0288b94`（B3.1a 独立 QA **CONDITIONAL PASS**）  
>  
> **贯穿边界（必须遵守）：**  
> B3.1a 的独立 QA 结论为 **CONDITIONAL PASS**。  
> 已完成条件性验收并确认实现的是 **执行安全基础设施**（Claim / Permit / SQLite 层 Workspace 互斥 / 结构化 Baseline 门禁 / Artifact Gate / Dispatcher token 等）。  
> 这不代表 Docker Sandbox 的 **真实执行能力**已经完成或通过验收（真实 create/start/inspect/exec/kill/remove、live Baseline、真实项目 ToolExecutor）。  
> 后续文档、代码与 QA 报告不得把基础设施测试 PASSED 表述为真隔离签收或 DOCKER_PASS。

---

## A. 历史条目（保留）

1. B3 产品代码未实现；Mock ≠ 真实 Docker。  
   **〔历史旁注 @ 86164a0〕** 「产品代码未实现」已过时：B3.0 foundation（`05cfd79`）与 B3.1a fencing（`2d2e185`→`86164a0`）已落地。**仍然有效：** Mock ≠ 真实 Docker；真隔离未签收。  
2. 真隔离签收仅 Linux+Docker；Windows CI 预期 NOT_RUN。  
   **〔现行〕** 仍成立；B3.1b 计划同此约束。  
3. B3.0 未批准前禁止编码与迁移。  
   **〔历史旁注〕** 冻结窗口约束。自 `05cfd79` 起 B3.0 已实现并 CONDITIONAL PASS；本句不再禁止 B3.0 编码史。  
4. 不改 B1/B2/B4 既有验收结论与实现语义。  
   **〔现行〕** 仍成立。  
5. Claim 后 provision：遗留「提前 create」容器若未清净仍有运维风险（设计假设）。  
   **〔现行〕** 仍为未用真容器验证的运维风险；B3.1b 计划 Attempt 中心 create，仍须处理遗留容器。  
6. LLM 在宿主机；容器默认 network=none——需外网工具需另策（未实现）。  
   **〔现行〕** 仍成立；B3.1b 最小范围不开放默认外网。  
7. STOP_FAILED 依赖运维清理；自动纠偏未保证。  
   **〔现行 · 未解决〕** 基础设施可将 Attempt 标 STOP_FAILED 并映射 Assignment；**真实容器无法停止 / remove 失败** 的 live 路径未验证；自动纠偏仍不保证。  
8. ReadonlyRootfs / 非 root 与第三方镜像兼容性**未用真镜像验证**。  
   **〔现行〕** 仍成立（属真实执行能力缺口）。  
9. Outbox 多 dispatcher 租约细节未落地；V1 倾向单 dispatcher（假设）。  
   **〔历史状态〕** 早期「倾向」表述。**已被强制单 Dispatcher 决策取代**（Decisions D14）。本条**不删除**。  
   **〔旁注 @ 86164a0〕** DB owner+fence_token 与 Outbox 条件更新——**B3.1a 已实现**（基础设施）。**仍不**证明 B4 文件 Queue 跨进程 claim；**仍无**跨 SQLite/File Queue 原子事务。  
10. 历史 Artifact 无 `attempt_generation` 行的拒绝策略依赖 Apply 钩子——**未接线、未测**。  
    **〔历史旁注 @ 86164a0〕** 正式 Apply 无条件 Artifact Gate + 缺三元组拒绝——**已接线并独立复验**（DEF-B31A-01/02）。历史无三元组 Artifact **默认拒绝** 策略仍适用；不得为兼容旧数据削弱正式门禁。  
11. **执行许可 / reclaim / kill / STOP_FAILED**：文档已定，**运行时未验证**。  
    **〔历史旁注 @ 86164a0〕** Permit Acquire/Reclaim（`BEGIN IMMEDIATE`）与 STOP_FAILED→Assignment 映射——**B3.1a 基础设施已实现并测**。**仍然未解决：** 真实 Docker **kill/interrupt 确认停止**（占位 `confirmed_stopped=False`）；真容器 STOP_FAILED live 路径未验证。  
12. **同 Attempt 工具并发**：V1 设计为串行——**未实现**。  
    **〔旁注〕** 真实 ToolExecutor 仍未开放；B3.1b 计划 `max_inflight_tools=1` 接在 Permit 上——**未编码验证**。  
13. **Orphan Scanner CAS**——**未编码**。  
    **〔现行〕** 仍成立；属 B3.1b 以后。  
14. **delivery_id + Queue 持久化幂等**——**未实现、未测**。  
    **〔现行 · 未解决〕** B3.1a 尚未证明 `delivery_id` 与 File Queue 之间的持久化幂等及跨进程重复投递幂等；不得宣称跨进程 Queue 重复执行问题已解决。  
15. **Artifact 三元组 + Apply 再校验**竞态——**仅有设计**。  
    **〔历史旁注 @ 86164a0〕** 门禁与 deny audit——**已实现并 QA**。并发竞态压测仍有限；不得等同「交付路径在真 Docker Agent 写下已证毕」。  
16. **宿主机文件 API 绕过** / 全量 I/O→ToolExecutor——**待编码验证**。  
    **〔现行 · 未解决〕** ToolExecutor 仍为 `UnimplementedToolExecutor`；Worker 仍可走 legacy `agent_runner` / 宿主机路径。**双路径并存期旁路风险未消除**（基础设施 ≠ 真实执行切断旁路）。  
17. **安全 baseline 与 tools_armed**——**门禁逻辑未实现**。  
    **〔历史旁注 @ 86164a0〕** 结构化证据 → `tools_armed` 门禁——**B3.1a 已实现**。**仍然未解决：** **live docker inspect** 证据源；Baseline 前禁用户项目代码的**真镜像**证明。  
18. 不得将本文件条目表述为「已在生产验证」。  
    **〔现行〕** 仍成立；亦不得将 B3.1a CONDITIONAL PASS 表述为真 Docker Sandbox 已通过。

---

## B. 既有冻结追加（保留）

19. Apply Claim/Lease——**未编码 · 未测**。  
    **〔历史旁注 @ 86164a0〕** Workspace Apply/Agent 写互斥（`workspace_coord`）——**B3.1a 已实现**。真实 Docker 工具写路径仍关闭。  
    该实现仅确认 **SQLite 层** Workspace 协调及互斥基础，**不代表**完整 Apply Lease 生命周期、Lease 过期后的旧 Writer 停止确认、真实 Docker 写入期间的 fencing 已完成。  
20. Queue 现状边界；**不**证明 B4 跨进程 claim。  
    **〔现行 · 未解决〕** 仍成立。  
21. Permit 原子性与遗留 tool_ops——**未实现**。  
    **〔历史旁注 @ 86164a0〕** Permit IMMEDIATE 路径——**B3.1a 已实现并测**。接真实 `docker exec` 后的遗留 tool_ops 行为仍待 B3.1b 验证。  
22. Worker↔Scanner 对称 CAS——**仅文档**。  
    **〔现行〕** 仍成立（Scanner 未编码）。  
23. Apply 门禁在 B3.1a——**未执行**。  
    **〔历史旁注 @ 86164a0〕** Artifact Gate 无条件执行 + DEF-01/02——**已执行并独立 QA**。  
24. Outbox **不得**描述为已解决 B4 跨进程 Queue claim。  
    **〔现行 · 未解决〕** 仍成立。

---

## C. 补充追加（保留）

25. Workspace 级 Apply Lease——**未实现**。  
    **〔历史旁注 @ 86164a0〕** Apply Operation + Workspace 状态分离与互斥——**B3.1a 已实现**（见 F37/F39）。  
    注意：Workspace 协调互斥**不等价于**完整的 Workspace Lease 过期、回收及旧 Writer 停止确认机制。真实 Docker 执行期间的 Lease fencing 仍未验证（见 C-26、G-40/41）。  
26. Lease 过期 ≠ 旧 Worker 已停——**仅设计**。  
    **〔现行 · 未解决〕** 仍成立；与 STOP_FAILED / 真中断确认相关。  
27. Apply 部分修改：V1 **仅隔离、不自动回滚**。  
    **〔现行〕** 策略仍成立（B3.1a 测过 DIRTY 隔离）。  
28. SQLite `BEGIN IMMEDIATE`——编码前为设计。  
    **〔历史旁注 @ 86164a0〕** **B3.1a 已编码**（`dbutil.immediate_transaction`）。  
29. Provision owner 条件——**未测**。  
    **〔现行〕** 真 Docker provision fencing 仍属 B3.1b / **未 live 验证**。  
30. `PENDING→CLAIMED` / Dispatcher 单例——**未实现**。  
    **〔历史旁注 @ 86164a0〕** Claim Gate + Dispatcher singleton——**B3.1a 基础设施已实现**。**未**嵌入生产 Worker 真 Docker 环。  
31. Baseline 1a/1b 顺序——**未执行**。  
    **〔历史旁注 @ 86164a0〕** 1a 结构化 Baseline 门禁——**已执行**。1b live inspect → arm → 首 Tool——**未执行**。

---

## D. 四项收尾追加（保留）

32. Provision × Docker create/start fencing——**未实现 · 未测**。  
    **〔现行 · 未解决〕** 仍成立（真实执行能力）。  
33. Dispatcher owner+token；**仍不**解决 B4 跨进程 claim——**未实现**。  
    **〔历史旁注 @ 86164a0〕** owner+token——**B3.1a 已实现**；**仍不**解决跨进程 Queue claim（未解决限制保留）。  
34. Apply V1=DIRTY 隔离；禁止 Lease 过期即新 Writer——  
    **〔历史旁注 @ 86164a0〕**  
    - Apply Operation 与 Workspace 状态分离、失败后 Workspace 保持 DIRTY：B3.1a 已实现并测试（F39 / T-APL-02）。  
    - Workspace Apply / Agent 写入 SQLite 协调互斥：B3.1a 已实现并测试（F37 / T-APL-08/09）。  
    - Lease 过期后的旧 Worker / Docker exec 停止确认、旧 Writer 失去实际 Workspace 写能力后才允许新 Writer：仍未通过真实 Docker 验证（见 C-26、G-40/41）。  
35. SQLite V1 部署边界——**未压测**。  
    **〔现行〕** 仍成立。

---

## F. 最终补充追加（不删 A–D）

36. **Docker start 项目代码边界**（可信固定启动命令；禁用户 ENTRYPOINT/CMD；Baseline 前禁用户代码；无法证明安全则不 armed）——**设计 · 未验证**（T-BASE-03/04；真实容器属 B3.1b）。  
    **〔现行 · 未解决〕** 仍成立；属真实执行能力，**不得**用 1a 门禁单测替代。  
37. **Apply ↔ Agent ToolExecutor Workspace 写互斥**——**〔历史〕**曾为未实现；**B3.1a 已实现** SQLite IMMEDIATE 协调（见 `workspace_coord` / `permit`；单测覆盖 T-APL-08/09）。真实 Docker 工具写路径仍关闭。  
38. **Dispatcher 检查→enqueue 窗口**：Outbox owner+token 条件更新——**B3.1a 已实现**；**仍无**跨 SQLite/File Queue 原子事务（T-DSP-03 覆盖迟到 fence）。  
39. **`apply_operation.status` ≠ `workspace.status`**：失败关 operation 且 Workspace 保持 dirty——**B3.1a 已实现**（T-APL-02）。

---

## G. B3.1a 追加（不删 A–F）

40. **真实 Docker kill/interrupt**：B3.1a 为 fail-closed 占位；Reclaim 无法确认停止 → STOP_FAILED——**未接真实容器**。  
    **〔现行 · 未解决〕** 仍成立。  
41. **真实 Baseline inspect / create/start/exec / 项目 Shell·读写·测试·构建**：仍关闭；Inspector 仅消费结构化证据（非 live docker inspect）。  
    **〔现行 · 未解决〕** 仍成立——此即「基础设施 ≠ 真实执行能力」的核心条目。  
42. **SQLite DDL Migration 中途失败整库回滚**：仍为 **NOT_RUN**（数据事务回滚有测）。  
43. **B4 文件 Queue 跨进程 claim**：仍不在 B3 证明范围。  
    **〔现行 · 未解决〕** 仍成立。  
44. **T-BASE-03/04 真镜像启动写禁**、**T-ORPH-***、**T-PRV-02/03 create 延迟**：属 B3.1b / 真 Docker —— **NOT_RUN**。  
    **〔现行〕** 仍成立。

---

## E. 明确非目标 / 阶段状态（修订 @ 86164a0）

- **〔历史约束〕** 「不启动 B3.0」：冻结审查期间的有效约束，**予以保留**，不得删除。  
  **〔历史状态〕** 自 Commit `05cfd793ece7fcd2ba556f1ac0975045fb39571c` 起，**B3.0 foundation 已实现**，独立 QA **CONDITIONAL PASS**。该句不再表示「禁止启动 B3.0 编码」。  
- **B3.0 范围**：仅基础架构（Schema/Migration、Provider 抽象、ToolExecutor/Permit/Outbox/Dispatcher/Workspace 数据契约与 fail-closed Docker 占位）。**不包含**真实 Docker 生命周期与真实项目工具执行。  
- **B3.1a（最新签收 @ `86164a0`）**：  
  - 独立 QA 结论：**CONDITIONAL PASS**（含 DEF-B31A-01 CONFIRMED、DEF-B31A-02 CLOSED、OBS-B31A-03 ELIMINATED）。  
  - **已完成：执行安全基础设施**——Claim `PENDING→CLAIMED`、Permit/Reclaim（IMMEDIATE）、Workspace Apply/Agent 写互斥、结构化 Baseline→`tools_armed`、Artifact Gate（正式 Apply 无条件 + deny audit）、Dispatcher owner+token / Outbox 条件更新、STOP_FAILED→Assignment 映射（占位 interrupt）。  
  - **未完成：Docker Sandbox 真实执行能力**——真实 create/start/inspect/exec/kill/remove、live Baseline、真实项目 ToolExecutor、Attempt 中心 Worker 环、宿主机旁路切断的 live 证明。  
  - **不得**将 CONDITIONAL PASS 解读为真隔离签收或 DOCKER_PASS。  
- **B3.1b**：仅有开发前实施计划文档；**未批准编码前**不得实现真实 Docker 生命周期；计划见 `B3_1B_IMPLEMENTATION_PLAN.md` 等。  
- **Migration 中途失败回滚（DDL）**：仍为 **NOT_RUN**。  
- 不改 B1/B2/B4 既有验收结论；不把基础设施测试冒充真实执行证据。

---

## H. B3.1a 签收状态旁注（不删 G）

45. **DEF-B31A-01**：正式 Apply 无条件 Artifact Gate — 独立复验 **CONFIRMED** @ `dd0d1db` / 再确认于 `86164a0`。  
46. **DEF-B31A-02**：Gate 拒绝写 `integration.apply.denied` — **CLOSED** @ `86164a0`。  
47. **OBS-B31A-03**：`_apply_integration_patches_locked` 绕过 — **ELIMINATED** @ `86164a0`（写入路径 `_enforce_apply_gates`）。  
48. **B3.1a 整体**：独立 QA **CONDITIONAL PASS**；完成的是执行安全基础设施，**不是**真实 Docker 执行能力。  
    - 指定回归套件：**167 passed / 0 failed**（@ `86164a0` 独立 QA 报告）。  
    - 该统计**不代表**真实 Docker Live 测试通过。

---

## I. B3.1b 计划阶段追加（设计 · 未编码 · 未验证）

49. **真实 Docker create/start/inspect/exec/kill/remove**：计划落在 `DockerRuntimeProvider`；**今日仍为 Placeholder fail-closed**（`b3/provider.py`）。  
50. **Live Baseline inspect**：计划由服务端 inspect 生成 evidence 并绑定 `container_id+attempt_id+generation`；**今日 Inspector 仅结构化证据**（`b3/baseline.py`）。  
51. **固定 digest 镜像 + 固定 boot（禁用户 ENTRYPOINT/CMD）**：计划见 `B3_1B_IMPLEMENTATION_PLAN` §8；**未用真镜像证明**（承 §36/§44）。  
52. **DockerToolExecutor + max_inflight_tools=1**：计划接线 `acquire_permit`；**今日仅 UnimplementedToolExecutor**。  
53. **Attempt 中心 Worker 环**：计划 `attempt_runtime` 接入 `execution_runner`；**今日 Worker 仍走** `execution_runner` → `agent_runner` / legacy `SafeDockerEnvironment`，**未**调用 `claim_attempt`→Baseline→ToolExecutor。  
54. **禁止宿主机 Local fallback（docker 模式）与宿主机文件 API 旁路**：设计约束；**双路径并存期误用风险未消除**（承 §16）。  
55. **STOP_FAILED 真中断确认**：计划 `DockerContainerInterrupt`；**今日 UnimplementedContainerInterrupt 恒 `confirmed_stopped=False`**。交付拒绝依赖 Artifact Gate 非 SUCCEEDED（基础设施已有）；真容器不可停场景 **未 live 验证**（承 §7/§40）。  
56. **remove 失败 / 孤儿容器**：B3.1b 计划记事件但不保证自动清扫；完整 Orphan Scanner 仍属更后阶段（承 §13/§44）。  
57. **Linux+Docker CI**：真隔离签收唯一环境；Windows 真隔离预期 **NOT_RUN**（承 §2）。  
58. **Integration Apply 目录 vs Attempt workspace_key**：若路径未统一，SQLite 互斥不自动等于盘级互斥——实施时必须绑定同一协调键。  
59. **SDK 可选依赖未安装**：计划 fail-closed；不得静默改 local 执行。  
60. **不得将 H/I 节表述为「B3.1b 已批准开发」或「真 Docker 已通过」。**

---

## J. 明确非目标（B3.1b 最小范围外）

- B3.2 allow_local 穷尽、digest/user 产品化策略深化（可部分在 1b 落地 digest，但不宣称 3.2 完成）  
- B3.3 Scanner/脏恢复运维闭环  
- B4 文件 Queue 跨进程 claim 证明  
- 容器内 LLM / 默认开放外网  
- 修改 B1/B2/B4 既有验收结论  
- 将 B3.1a 基础设施签收表述为 Docker Sandbox 真实执行能力已具备
