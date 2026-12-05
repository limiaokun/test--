# B3 Docker Sandbox — 已知限制（冻结候选）

> 基线：`0399299` · **追加不删** · 设计假设 ≠ 已验证能力

---

## A. 历史条目（保留）

1. B3 产品代码未实现；Mock ≠ 真实 Docker。  
2. 真隔离签收仅 Linux+Docker；Windows CI 预期 NOT_RUN。  
3. B3.0 未批准前禁止编码与迁移。  
4. 不改 B1/B2/B4 既有验收结论与实现语义。  
5. Claim 后 provision：遗留「提前 create」容器若未清净仍有运维风险（设计假设）。  
6. LLM 在宿主机；容器默认 network=none——需外网工具需另策（未实现）。  
7. STOP_FAILED 依赖运维清理；自动纠偏未保证。  
8. ReadonlyRootfs / 非 root 与第三方镜像兼容性**未用真镜像验证**。  
9. Outbox 多 dispatcher 租约细节未落地；V1 倾向单 dispatcher（假设）。  
   **〔历史状态〕** 本条记录早期「倾向」表述。**已被当前强制单 Dispatcher 决策取代**（见 Decisions D14；Review §3.1 owner+fence_token）。本条**不删除**，但不得再当作现行「仅假设、非强制」的有效决策引用。现行要求：DB 强制单实例 + token fencing（**仍未实现/未验证**）。  
10. 历史 Artifact 无 `attempt_generation` 行的拒绝策略依赖 Apply 钩子——**未接线、未测**。  
11. **执行许可 / reclaim / kill / STOP_FAILED**：文档已定，**运行时未验证**。  
12. **同 Attempt 工具并发**：V1 设计为串行——**未实现**。  
13. **Orphan Scanner CAS**——**未编码**。  
14. **delivery_id + Queue 持久化幂等**——**未实现、未测**。  
15. **Artifact 三元组 + Apply 再校验**竞态——**仅有设计**。  
16. **宿主机文件 API 绕过** / 全量 I/O→ToolExecutor——**待编码验证**。  
17. **安全 baseline 与 tools_armed**——**门禁逻辑未实现**。  
18. 不得将本文件条目表述为「已在生产验证」。

---

## B. 既有冻结追加（保留）

19. Apply Claim/Lease——**未编码 · 未测**。  
20. Queue 现状边界；**不**证明 B4 跨进程 claim。  
21. Permit 原子性与遗留 tool_ops——**未实现**。  
22. Worker↔Scanner 对称 CAS——**仅文档**。  
23. Apply 门禁在 B3.1a——**未执行**。  
24. Outbox **不得**描述为已解决 B4 跨进程 Queue claim。

---

## C. 补充追加（保留）

25. Workspace 级 Apply Lease——**未实现**。  
26. Lease 过期 ≠ 旧 Worker 已停——**仅设计**。  
27. Apply 部分修改：V1 **仅隔离、不自动回滚**。  
28. SQLite `BEGIN IMMEDIATE`——编码前为设计。  
29. Provision owner 条件——**未测**。  
30. `PENDING→CLAIMED` / Dispatcher 单例——**未实现**。  
31. Baseline 1a/1b 顺序——**未执行**。

---

## D. 四项收尾追加（保留）

32. Provision × Docker create/start fencing——**未实现 · 未测**。  
33. Dispatcher owner+token；**仍不**解决 B4 跨进程 claim——**未实现**。  
34. Apply V1=dirty 隔离；禁止 Lease 过期即新 Writer——**未编码**。  
35. SQLite V1 部署边界——**未压测**。

---

## F. 最终补充追加（不删 A–D）

36. **Docker start 项目代码边界**（可信固定启动命令；禁用户 ENTRYPOINT/CMD；Baseline 前禁用户代码；无法证明安全则不 armed）——**设计 · 未验证**（T-BASE-03/04）。  
37. **Apply ↔ Agent ToolExecutor Workspace 写互斥**——**未实现**；测试须真实状态/写入（T-APL-08/09）。  
38. **Dispatcher 检查→enqueue 窗口**：Outbox 须 owner+token 条件更新；迟到 job 靠幂等+CLAIMED；**无**跨 SQLite/File Queue 原子事务——**未实现**（T-DSP-03）。  
39. **`apply_operation.status` ≠ `workspace.status`**：失败可关 operation，Workspace 保持 dirty；operation 终态不自动解锁——**未实现**（T-APL-02 修订语义）。

---

## E. 明确非目标 / 阶段状态（本冻结 · 追加修订）

- **〔历史约束〕** 「不启动 B3.0」：冻结审查期间的有效约束，**予以保留**，不得删除。  
  **〔历史状态〕** 该句描述的是架构冻结窗口。自 Commit `05cfd793ece7fcd2ba556f1ac0975045fb39571c` 起，**B3.0 foundation 已实现**，独立 QA 结论为 **CONDITIONAL PASS**。本条历史措辞不再表示「禁止启动 B3.0 编码」。  
- **B3.0 范围**：仅基础架构（Schema/Migration、Provider 抽象、ToolExecutor/Permit/Outbox/Dispatcher/Workspace 数据契约与 fail-closed Docker 占位）。**不包含**真实 Docker 生命周期（create/start/inspect/exec/kill/remove）与真实项目工具执行。  
- **B3.1a**：尚未完成（Permit Acquire/Reclaim、Apply/Agent 写互斥运行时、Baseline Inspector 门禁等仍属后续阶段）。  
- **Migration 中途失败回滚**：仍为 **NOT_RUN**（未作为本阶段已验证能力）。  
- 不扩大审查范围；不改 B1/B2/B4 既有验收结论。  
- 本轮文档归档修订：不修改产品实现代码、数据库迁移或测试实现。
