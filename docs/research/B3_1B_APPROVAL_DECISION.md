# B3.1b 实施计划 — 审批决定（Agent B）

> 日期：2026-12-06  
> 审查基线：`86164a0d96ee7a4e731bad5d0e0654eeb0288b94`  
> B3.1a：CONDITIONAL PASS（基础设施；**非** Docker Live）  
> 配套：[`B3_1B_PLAN_REVIEW.md`](./B3_1B_PLAN_REVIEW.md) · [`B3_1B_SECURITY_GAP_MATRIX.md`](./B3_1B_SECURITY_GAP_MATRIX.md)

---

## 最终审批结论

# **REJECTED**

**不允许**按当前计划开始 B3.1b 产品编码或真实 Docker 生命周期实现。

---

## 审批依据

1. **Critical — Attempt/Queue 实体关系未定义**（GAP-A1/A2）  
   源码显示 `dispatch_attempt_id`（`disp_*`）与 `execution_attempts.id`（`att_*`）分离，生产路径不创建 Attempt；计划仅有 `ensure ExecutionAttempt row`，无唯一性、幂等、失败 fail-closed 算法。

2. **Critical — create→bind 崩溃窗口无 B3.1b 内确定性归属**（GAP-B1）  
   Docker API 与 SQLite 非原子；计划将孤儿主要推给 B3.3，未规定 Name/labels 恢复或等价 fail-closed。

3. **Critical — 旧 Docker exec / Workspace 写能力**（GAP-C1/C2/C3，对齐冻结 Limitations **D-34 / C-26**）  
   计划与 T-1B-14 将 generation/Permit CAS 失败当作安全证明；**数据库执行权失效 ≠ 进程停止 ≠ 写能力消失**。不得在未确认停止时授予新 Writer。

4. **Critical — 终态排序**（GAP-E1）  
   `SUCCEEDED → interrupt` 语序允许未确认停止即进入可交付态；与交付门禁安全冲突（须先 confirmed stop 才可 SUCCEEDED）。

5. **High/Critical — 写锁与超时**（GAP-D2/H1）及 **物理路径未决议**（GAP-D1）  
   与 Apply 互斥、旧 Writer 隔离直接相关。

6. 测试矩阵分层正确，但 **未覆盖**上述 Critical 场景的可执行验收行（GAP-T1）。

文档结构完整、模块列表完整、Agent A 自评「交审查」**不足以**批准。

---

## 遗留条件（修订后再审时必须关闭）

| # | 条件 | 关闭方式 |
| --- | --- | --- |
| 1 | Attempt↔Queue↔Execution 关系与幂等算法成文 | 计划专节 + 伪代码；审查勾销 GAP-A* |
| 2 | create/bind 窗口 Name/labels 恢复或 fail-closed | 计划算法 + 拟测 L-LIVE/L-FC；不依赖完整 B3.3 Scanner |
| 3 | 停止确认 ≫ 新 Writer / SUCCEEDED | 状态机重写；对齐 D-34；补旧 exec live 测试 |
| 4 | Workspace 物理路径与 Apply 模型决议 | (同树互斥) 或 (显式永不共享) + 测试 |
| 5 | Baseline 字段映射 + 资源/端口/device | 对照表；缺失 fail-closed |
| 6 | 宿主机 I/O 旁路清单 + Artifact 只读边界 | 入口表 |
| 7 | Tool 超时/取消与 exec 终止、写锁持有 | 计划 + 矩阵行 |

关闭以上 Critical/必选 High 后，可申请 **重新审查**（仍可能 CONDITIONAL APPROVAL，而非自动 APPROVED）。

---

## 明确不在本次拒绝范围内的事项

- B4 文件 Queue 跨进程 claim（非 B3.1b 目标）  
- 完整 Orphan Scanner 产品化（B3.3）；**但**核心路径归属不得因此空缺  
- Windows 真隔离签收  
- 修改 B1/B2/B4 验收结论  
- 冻结版 Known Limitations 正文（本轮未改）

---

## 允许执行的下一步

1. **Agent A：** 按 `B3_1B_PLAN_REVIEW.md` 退回清单修订实施计划 / Dependency Map / 测试矩阵（**仍禁止**改产品代码、禁真 Docker 实现）。  
2. **Agent B：** 对修订稿再审；仅当 Critical 关闭后才可给出 APPROVED 或 CONDITIONAL APPROVAL。  
3. **产品负责人：** 在 Agent B **非 REJECTED** 结论出现前，**不批准** B3.1b 编码。  

**Agent B 不自行批准 Agent A 开始编码。**

---

## 冻结记录（上下文）

| 项 | 值 |
| --- | --- |
| 状态核对基线 | `86164a0` |
| B3.1a | CONDITIONAL PASS（基础设施） |
| 真实 Docker | NOT_RUN |
| 本轮 Docker Live | 未执行 |
| 本轮产品代码 | 未修改 |
