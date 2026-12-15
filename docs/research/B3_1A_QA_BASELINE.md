# B3.1a Docker Sandbox — QA Baseline（Agent B）

> 日期：2026-12-06  
> 角色：独立 QA  
> 产品代码修改：**无**

---

## 1. 验收对象

| 项 | 值 |
| --- | --- |
| B3.0 基线 | `05cfd793ece7fcd2ba556f1ac0975045fb39571c` |
| **验收 SHA（Agent A B3.1a）** | `2d2e1856ef2816998bc36ba2ae6dd467ed48a9f1` |
| Commit 说明 | `Implement B3.1a fencing, workspace mutex, and baseline gates.` |
| Worktree | `%TEMP%\b3-1a-qa-2d2e185` |
| Worktree HEAD | `2d2e1856ef2816998bc36ba2ae6dd467ed48a9f1`（一致） |
| B3.0 是否祖先 | **是**（`merge-base --is-ancestor` exit 0） |
| 执行前 porcelain | **空** |

主仓工作区脏且含无关未跟踪文件 — **未用于执行**。

---

## 2. 环境

| 项 | 值 |
| --- | --- |
| OS | Windows 10 · PowerShell |
| Python / pytest | 3.13.14 / 8.4.2（主仓 `.venv`，`PYTHONPATH`=worktree） |
| DB | 真实文件 SQLite + 独立连接 |
| 真实 Docker | **不要求 / 不作为 DOCKER_PASS** |

---

## 3. B3.1a 变更范围（相对 `05cfd79`）

产品相关：

- 新增：`permit.py`, `workspace_coord.py`, `baseline.py`, `claim.py`, `dispatcher_lease.py`, `artifact_gate.py`, `dbutil.py`, `interrupt.py`, `stop_failed.py`, `schema_b31a.py`
- 接线：`migrate.py` HEAD→`20261206_b3_1a_fencing_workspace`；`db.py`；`store.py`（artifact 列）；`integration_manager.py`（**可选** `enforce_b3_artifact_gate`）
- 测试：`tests/test_b3_1a_fencing.py`（Agent A）
- 文档：`B3_KNOWN_LIMITATIONS.md` §G

**预检：** `platform/b3` 无 Docker SDK create/start/exec；`UnimplementedToolExecutor` / `DockerPlaceholderProvider` / `UnimplementedContainerInterrupt` 仍 fail-closed。

**风险预标：** `apply_integration_patches(..., enforce_b3_artifact_gate=False)` 默认关闭三元组门禁 — QA-04 重点核实。

---

## 4. Agent B 新增（本轮）

- `tests/test_b3_1a_independent_qa.py`
- `docs/research/B3_1A_QA_BASELINE.md` / `B3_1A_QA_REPORT.md` / `B3_1A_QA_MATRIX.json`

---

## 5. 预判 NOT_RUN / 非 DOCKER_PASS

| 项 | 预期 |
| --- | --- |
| 真实 Docker create/start/exec/kill | NOT_RUN（必须仍关闭） |
| Linux 隔离 / live Baseline inspect | NOT_RUN / MOCK 证据单独标 |
| B4 File Queue 跨进程 claim | NOT_RUN（不得宣称解决） |
| SQLite DDL Migration 中途整库回滚 | 探针后判定 |
