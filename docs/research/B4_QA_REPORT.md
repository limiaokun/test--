# B4 Assignment 调度系统 — 独立 QA 报告

> 角色：Agent B（独立 QA / Auditor）  
> 日期：2026-12-05  
> 产品代码修改：**无**  
> 基线：[`B4_QA_BASELINE.md`](./B4_QA_BASELINE.md)  
> 机器结果：[`B4_QA_RESULTS.json`](./B4_QA_RESULTS.json)

---

## 最终验收结论

**CONDITIONAL PASS**

独立套件 **20 passed**；含 Agent A 自测交叉对照与 B1/B2/B2.1 回归合计 **82 passed / 0 failed**。未发现 Critical / High 缺陷。

条件（不得省略）：

1. **B4 无独立 git commit** — 验收对象为工作区未提交快照（HEAD=`8e3f0a6` 仍为 B2 钉扎）。  
2. **跨进程文件 Queue claim 绝对安全：NOT_RUN**（Known Limitation）；仅证明 Assignment 行 `QUEUED→RUNNING` 在多进程 SQLite 下可收敛。  
3. **无优先级 aging** — 不得声称已解决饥饿。  
4. **完整 `process_one_job` Worker 子进程 + 真实 Agent 运行时：NOT_RUN** — 本轮用可控 `dispatch` / `claim` / `complete` 链路。  
5. Assignment **无一等 Repository 字段**；跨 Repo 隔离依赖 Plan/Execute 路径（部分 POL-06/07 记 NOT_RUN）。

---

## A. 测试环境与对象一致性

| 项 | 值 |
| --- | --- |
| Git HEAD | `8e3f0a672e5b497ebfa6ae03a4ea05776e7b74b9` |
| B2 归档 | `c8f04a3`（+ `68f1b69` / `8e3f0a6`） |
| B4 Commit | **无** — 与 Agent A「已实现」文档不一致，已在 Baseline 标明 |
| Python / pytest | 3.13.14 / 8.4.2 |
| DB / Queue | tmp SQLite + file queue |

Agent B 新增：

- `tests/test_b4_assignment_independent_qa.py`
- `tests/test_b4_assignment_concurrency.py`
- `tests/test_b4_assignment_policy_isolation.py`

```bash
uv run pytest tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py -v --tb=line
# → 20 passed

uv run pytest tests/test_b4_assignment_scheduler.py \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py \
  tests/test_b1_policy_independent_qa.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py -v --tb=line
# → 82 passed in 172.67s
```

---

## B. 统计

| 状态 | 数量（矩阵项，含回归/限制项） |
| --- | ---: |
| PASSED | 24 |
| FAILED | 0 |
| BLOCKED | 0 |
| NOT_RUN | 9 |

独立可执行用例：`20 passed`。

---

## C. 缺陷清单

**无 Critical / High / Medium 缺陷提交给 Agent A。**

观察项（非 FAIL）：

| ID | 级别 | 说明 |
| --- | --- | --- |
| OBS-B4-01 | Info | B4 未提交；签收无法钉扎 SHA |
| OBS-B4-02 | Info | `create_orchestration_run` 返回的 Assignment 在 `start` 后易陈旧（PENDING vs READY）— 测试需刷新；产品 API 调用方应注意 |
| OBS-B4-03 | Limit | 文件队列跨进程 claim 未证明 |
| OBS-B4-04 | Limit | 无 priority aging |

---

## D. 分组结论

### D.1 数据模型

Assignment 为独立 `orcas_*` 实体，关联 orch run / plan_task / agent；`required_capabilities` / `priority` / `retry_*` 可持久化；跨 tenant GET **隔离**（HTTP 404）。

### D.2 状态机

合法路径 READY→QUEUED→RUNNING→SUCCEEDED 有 DB 时间戳证据。非法 `expected_status` 更新返回 None；CANCELLED 不能再进 RUNNING；重复 claim 幂等。

READY 文档别名 ASSIGNED：**属实**（实现用 READY）。

### D.3 能力匹配

别名词表匹配通过；DISABLED / 并发满员排除并给出 `rejected` 原因。V1 **优先绑定已有 agent**，非全局闲置池（与 Known Limitations 一致）。

### D.4 优先级

`(-priority, created_at, id)` 在 budget=1 时高优先先入队。**无 aging** → 饥饿限制保留。

### D.5 并发

- 同进程 8 线程 dispatch：**单胜者**；slot=1。  
- 同进程 claim：**单一 started_at**。  
- Agent `max_concurrent_assignments`：**第二 Assignment 拒绝**。  
- **真实 4 进程** claim 共享 SQLite：**DB 终态 RUNNING 一致**。  
- 文件 Queue 多进程绝对安全：**NOT_RUN**（不得夸大 CONC-04）。

### D.6 Queue / Worker 链路

覆盖：create → start(READY) → dispatch(QUEUED+enqueue Gate) → claim(RUNNING) → complete。  
**未**拉起独立 Worker 进程跑完整 `process_one_job`（记 NOT_RUN）。Agent 执行器用可控入队，**非**真实 LLM。

### D.7 Policy

撤销 / 过期 Decision 阻止 dispatch（非 QUEUED + `assignment.dispatch.denied`）。无 Plan/无 Repo 实例 execute 拒绝。B1 Retry/Recovery/Claim 回归通过。内部 `dispatch_assignment` 仍走 Gate。

### D.8 隔离

跨 tenant 读/取消拒绝；错误 tenant 的 `cancel_assignment` 不污染源 Assignment。

### D.9 取消

Queue 前 / QUEUED 后取消有效；取消后不能 claim 为 RUNNING。执行中强制中断：**不要求、未宣称**。

### D.10 Audit

至少验证 `assignment.queued` / `assignment.started` / `assignment.cancelled` / `assignment.dispatch.denied`；detail 未见 oauth secret。

### D.11 回归

B1 + B2 + B2.1：**无回退**。

---

## E. 对 Agent A 的要求（非本 Agent 实施）

1. **提交 B4 实现**，给出可钉扎 Commit SHA 后再做一次冒烟复验。  
2. 勿将文件队列跨进程安全写入验收 PASS。  
3. 若需 Assignment 级 Repository 隔离，应补一等字段或显式绑定校验。  
4. 建议补：Worker 子进程 E2E、lease 过期→RETRY、RETRY 中撤销审批。

---

## 签收语句

**B4 = CONDITIONAL PASS**（Agent B，2026-12-05）。

在满足上述条件、且 Agent A 后续提交可钉扎实现的前提下，可进入后续阶段；跨进程 Queue 与完整 Worker E2E 不得用本次结果替代。
