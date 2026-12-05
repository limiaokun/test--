# B2.1 独立复验报告（Agent B）

> 角色：Agent B（独立 QA）  
> 日期：2026-12-05  
> 产品代码修改：**无**（仅新增独立测试 `tests/test_b2_1_independent_qa.py`）  
> 机器结果：[`b2_1_test_results.json`](./b2_1_test_results.json)  
> 前置：B2 CONDITIONAL PASS；Agent A 交接 [`B2_1_AGENT_A_HANDOFF.md`](./B2_1_AGENT_A_HANDOFF.md)

---

## 最终验收结论

**CONDITIONAL PASS**

B2.1 要求补齐的跨 User / Project / Repository 隔离项均已**独立实跑通过**（拒绝码、无 `APPLIED`、Workspace 无目标文件、Audit 存在）。B1/B2 回归未回退。Apply 授权生效边界文档与代码双 Gate 位置一致，且**未**宣称未实现的事务原子性。

残留条件同 B2（远程 GitHub BLOCKED、跨进程锁 NOT_RUN、中途撤销不中断 `git apply`），不构成 B2.1 Critical/High 未关闭缺陷。

---

## A. 测试环境

| 项 | 值 |
| --- | --- |
| Git HEAD | `306d634b660a59a47efa5ae4ca46e4e4a6e23f89` |
| 工作区 | 含 Agent A B2.1 未提交改动（`delivery_policy` / `store` / `http_api` 等） |
| Python | 3.13.14 · pytest 8.4.2 |
| DB | 每例 `tmp_path` SQLite |
| 污染 | 未写开发库 |

```bash
uv run pytest tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_patch_delivery_gate.py \
  tests/test_platform_integration_apply_delivery.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b1_policy_independent_qa.py -v --tb=line
# → 57 passed in 132.98s
```

Agent A 自测套件仅作交叉对照；结论以 `test_b2_1_independent_qa.py` 为准。

---

## B. 测试统计

| 状态 | 数量 |
| --- | ---: |
| PASSED | 10（矩阵项，含回归/文档核对） |
| FAILED | 0 |
| BLOCKED | 1（远程 GitHub PR） |
| NOT_RUN | 1（跨进程锁） |

独立套件：`6 passed`。合计回归：`57 passed`。

---

## C. 缺陷列表

**无 Critical / High / Medium 缺陷。**

---

## D. 核心复验结论

| # | 检查项 | 结果 |
| --- | --- | --- |
| 1 | PAUTH-005 错误用户审批 | **PASSED** — `actor_not_member` |
| 2 | PAUTH-006 / PV-006 错误 Project | **PASSED** — `project_mismatch`；HTTP 403 |
| 3 | PAUTH-007 / PV-005 错误 Repository | **PASSED** — `repository_mismatch` |
| 4 | DPR-007 错误 Repository Deliver | **PASSED** |
| 5 | DPR-008 错误 Project Deliver | **PASSED** |
| 6 | 拒绝后 Workspace 不变 | **PASSED** — 无 `feat.txt`、无 `APPLIED` |
| 7 | 拒绝有 Audit | **PASSED** — `patch.apply.denied` / `delivery.publish.denied` |
| 8 | 内部 Service 绕过 HTTP | **PASSED** — 直接 `apply_integration_patches` 仍拒绝 |
| 9 | Apply 双 Gate 与文档 §5 | **PASSED** — `integration_manager.py` L404（入口）与 L598（`apply_patch` 前） |
| 10 | B1/B2 回归 | **PASSED** |

### 授权生效边界（文档核对）

- 入口 Gate + 副作用前二次 Gate：**属实**。  
- 不声称中途撤销可打断 `git apply`：**文档表述可接受**。  
- 授权生效边界定义为「二次 Gate 通过时刻」：**与实现一致**。

---

## E. 相对 B2 报告的状态变更

此前 B2 报告中 NOT_RUN 的隔离矩阵，本轮独立复验后：

| ID | B2 | B2.1 |
| --- | --- | --- |
| PAUTH-005 | NOT_RUN | **PASSED** |
| PAUTH-006 | NOT_RUN | **PASSED** |
| PAUTH-007 | NOT_RUN | **PASSED** |
| PV-005 | NOT_RUN | **PASSED** |
| PV-006 | NOT_RUN | **PASSED** |
| DPR-007 | NOT_RUN | **PASSED** |
| DPR-008 | NOT_RUN | **PASSED** |

B2 整体签收仍为 **CONDITIONAL PASS**（远程 PR / 跨进程锁等条件未消失）；B2.1 补充目标 **关闭**。

---

## 签收语句

**B2.1 = CONDITIONAL PASS**（Agent B，2026-12-05）。

可在保留既有 B2 条件的前提下继续后续阶段；远程 GitHub 与跨进程锁仍需环境具备后补测。
