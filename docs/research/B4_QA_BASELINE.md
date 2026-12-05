# B4 QA Baseline（Agent B）

> 日期：2026-12-05  
> 角色：独立 QA / Auditor  
> 原则：不修改产品实现；不采信 Agent A 自测为独立证据。

---

## 1. 提交与工作区

| 项 | 值 |
| --- | --- |
| 当前 Git HEAD | `8e3f0a672e5b497ebfa6ae03a4ea05776e7b74b9` |
| HEAD 含义 | Pin B2 acceptance（非 B4 实现提交） |
| B2/B2.1 归档 Commit | `c8f04a348d24c45ef02fc66238245294a0ac897c`（证据归档）+ 后续 `68f1b69` / `8e3f0a6` 钉扎 |
| **Agent A 声称的 B4 Commit** | **不存在独立 git commit** |
| **实际测试对象** | **工作区未提交改动**（见下） |

### 不一致声明（必须）

Agent A 文档称「已实现 V1」，但 **HEAD 仍为 B2 归档钉扎**。B4 产品代码与 Agent A 测试均在 **未提交工作区**：

**已修改（相对 HEAD）：**

- `issue_fix_bot/platform/db.py`
- `issue_fix_bot/platform/store.py`
- `issue_fix_bot/platform/http_api.py`
- `issue_fix_bot/platform/runtime_adapter.py`
- `issue_fix_bot/platform/execution_runner.py`
- `issue_fix_bot/queue.py`
- （另有前端 / research 无关改动）

**未跟踪（B4 核心）：**

- `issue_fix_bot/platform/assignment_scheduler.py`
- `issue_fix_bot/platform/execution_environment.py`
- `tests/test_b4_assignment_scheduler.py`（Agent A 自测）
- `docs/research/B4_*.md`

→ 独立 QA **针对上述工作区快照** 验收，并明确：**无单一「B4 测试 Commit SHA」可钉扎**，除非后续 Agent A 提交。

工作区：**不干净**。

---

## 2. 测试环境

| 项 | 值 |
| --- | --- |
| OS | Windows 10 · PowerShell |
| Python | 3.13.14 |
| pytest | 8.4.2（uv） |
| DB | 每例 `tmp_path` SQLite |
| Queue | 文件队列 `.issue-fix-bot/queue` |
| 多进程 | Windows 可起 `multiprocessing`；跨机 / 多 DB 文件 **不在范围** |
| GitHub 凭据 | 无（远程 Delivery 仍 BLOCKED，非 B4 核心） |

---

## 3. Agent B 新增测试文件

- `tests/test_b4_assignment_independent_qa.py` — 模型 / 状态机 / 能力 / 优先级 / 链路 / 取消 / audit  
- `tests/test_b4_assignment_concurrency.py` — 同进程并发；跨进程探针  
- `tests/test_b4_assignment_policy_isolation.py` — Policy Gate + 跨 User/Tenant 隔离  

交付报告：

- `docs/research/B4_QA_REPORT.md`
- `docs/research/B4_QA_RESULTS.json`
- 本文 `B4_QA_BASELINE.md`

---

## 4. 回归入口

```text
tests/test_b1_policy_independent_qa.py
tests/test_platform_policy_execution_gate.py
tests/test_b2_independent_qa.py
tests/test_b2_1_independent_qa.py
tests/test_b2_1_isolation_gate.py
```

---

## 5. 预先判定可能无法完整执行的项

| 项 | 预期状态 | 原因 |
| --- | --- | --- |
| 跨进程 / 多机 Queue claim 绝对安全 | NOT_RUN 或有限探针 | Agent A Known Limitation；文件队列进程内锁 |
| Priority aging / 防饥饿 | NOT_RUN（记限制） | V1 明确无 aging |
| 真实 Agent LLM 执行 | NOT_RUN | 使用可控入队链路；区分 Mock Agent vs 真实 Worker claim |
| Docker / B3 | NOT_RUN | 非 B4 范围 |
| 远程 GitHub | BLOCKED | 无凭据 |

---

## 6. Agent A 自测对照（非独立证据）

`tests/test_b4_assignment_scheduler.py`（约 10 用例）：生命周期、依赖、同进程 tick 并发、cancel、disabled、HTTP、retry。  
**不作为 PASSED 证据**；仅交叉对照。

---

## 7. 执行摘要（复验后回填）

| 套件 | 结果 |
| --- | --- |
| Agent B 独立三文件 | 20 passed |
| 含 A 自测 + B1/B2/B2.1 回归 | 82 passed |
| 结论 | **CONDITIONAL PASS** — 见 `B4_QA_REPORT.md` |
