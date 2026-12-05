# B4 Assignment 调度 — 最终验收归档

> 归档日期：2026-12-05  
> 性质：**验收归档 only** — 不修改 Agent B 结论；**不得**签收无条件 PASS。

---

## 1. 验收结论（固定）

| 范围 | 结论 |
| --- | --- |
| **B4** | **CONDITIONAL PASS** |

依据：

- [`B4_ARCHITECTURE_REVIEW.md`](./B4_ARCHITECTURE_REVIEW.md)
- [`B4_IMPLEMENTATION.md`](./B4_IMPLEMENTATION.md) / [`B4_TEST_GUIDE.md`](./B4_TEST_GUIDE.md) / [`B4_KNOWN_LIMITATIONS.md`](./B4_KNOWN_LIMITATIONS.md)
- [`B4_QA_BASELINE.md`](./B4_QA_BASELINE.md)
- [`B4_QA_REPORT.md`](./B4_QA_REPORT.md) + [`B4_QA_RESULTS.json`](./B4_QA_RESULTS.json)

---

## 2. 已独立验证的能力

- Assignment 持久化 capabilities / priority / retry；跨 tenant GET 隔离。  
- 状态机 READY→QUEUED→RUNNING→SUCCEEDED；非法转移拒绝；claim 幂等。  
- Capability 别名匹配；DISABLED / 并发满员排除。  
- Priority 排序（budget=1 高优先先入队）；**无 aging**。  
- 同进程多线程 dispatch/claim 单胜者；Agent `max_concurrent` 限制；多进程 Assignment 行 claim 可收敛。  
- 撤销/过期 Decision 阻止 dispatch；B1/B2/B2.1 回归未回退。  
- Queue 前/后取消有效；关键审计事件存在。

独立套件：**20 passed**；含回归合计：**82 passed / 0 failed**（Agent B）。Critical / High：**无**。

---

## 3. 明确保留的条件（仍为条件，非 FAIL）

1. **跨进程文件 Queue claim 绝对安全：NOT_RUN**（Known Limitation）。CONC-04 仅证明 Assignment 行在共享 SQLite 上可收敛，不得夸大。  
2. **无优先级 aging** — 不得声称已解决低优先级饥饿。  
3. **完整 `process_one_job` Worker 子进程 + 真实 Agent 运行时：NOT_RUN** — 本轮用可控 dispatch/claim/complete。  
4. **Assignment 无一等 Repository 字段** — 跨 Repo 隔离依赖 Plan/Execute 路径（POL-06/07 部分 NOT_RUN）。  
5. **B1/B2 残留条件不变**（见各自归档）。

另：lease 过期→RETRY、RETRY 中撤销审批等为建议增强，**非**本轮 FAIL。

本归档 **不** 将上述条件改写为已解决。

---

## 4. 版本钉扎

| 项 | 值 |
| --- | --- |
| Agent B 复验时 HEAD（B2 钉扎） | `8e3f0a672e5b497ebfa6ae03a4ea05776e7b74b9` |
| B2/B2.1 归档 | `c8f04a348d24c45ef02fc66238245294a0ac897c` |
| B4 实现 + 本归档提交 | `9c20626df272ba0bfc50892b50e29f67dbbf9d61` |

归档提交范围：**仅** B4 Assignment 调度产品代码、Agent A/B 测试、B4 research 文档与 QA 证据。  
**未**纳入：P0 Validation Center 前端/后端、B3 Docker、B5 Workflow、其他无关 research。

---

## 5. 测试结果摘要（Agent B，不改写）

| 套件 | 结果 |
| --- | --- |
| B4 独立 QA | 20 passed（`B4_QA_RESULTS.json`） |
| Combined + B1/B2 回归 | 82 passed / 0 failed |
| Critical / High 未关闭缺陷 | **无** |

---

## 6. 最终决定

**B4 以 CONDITIONAL PASS 归档。**

允许在保留 §3 条件的前提下进入后续阶段（如 B3），但不得声称 B4 为无条件 PASS，不得声称跨进程文件 Queue 绝对安全、priority aging、完整 Worker E2E、或 Assignment 一等 Repository 隔离已验收。
