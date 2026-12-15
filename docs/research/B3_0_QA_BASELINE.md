# B3.0 Docker Sandbox — QA Baseline（Agent B）

> 日期：2026-12-06  
> 角色：独立 QA  
> 产品代码修改：**无**

---

## 1. 验收对象

| 项 | 值 |
| --- | --- |
| 基线（任务书） | `0399299a149b2c083d98b8856436b559720cac6e` |
| **验收 SHA（Agent A B3.0）** | `05cfd793ece7fcd2ba556f1ac0975045fb39571c` |
| Commit 说明 | `Implement B3.0 sandbox foundation: schema, providers, and contracts.` |
| Worktree | `%TEMP%\b3-0-qa-05cfd79` |
| Worktree HEAD | `05cfd793ece7fcd2ba556f1ac0975045fb39571c`（一致） |
| 执行前 porcelain | **空** |
| 执行后 | 仅 Agent B 未跟踪：`tests/test_b3_0_independent_qa.py`、`*.log` |

主仓工作区脏且含无关未跟踪文件 — **未用于执行**。

---

## 2. 环境

| 项 | 值 |
| --- | --- |
| OS | Windows 10 · PowerShell |
| Python / pytest | 3.13.14 / 8.4.2（主仓 `.venv`） |
| DB | tmp SQLite |
| 真实 Docker | **不要求 / 未作为通过证据** |

---

## 3. B3.0 变更范围（相对基线链路）

相对 `0399299`…`05cfd79` 产品相关：

- 新增 `issue_fix_bot/platform/b3/*`（schema/repository/provider/contracts/models）
- `db.py` / `migrate.py` / `execution_environment.py` 接线
- `tests/test_b3_0_foundation.py`（Agent A）
- 架构文档更新

**审查结论（预检）：** B3.0 包内为 foundation；Docker Provider 为 fail-closed placeholder；`UnimplementedToolExecutor` 拒绝真实工具。遗留 `sandbox_manager.py` Docker create 路径为**既有**代码，非本 Commit 新增开放。

---

## 4. Agent B 新增

- `tests/test_b3_0_independent_qa.py`（独立；不依赖 A 自测为证据）
- 本 Baseline / Report / Matrix

---

## 5. 预判 NOT_RUN / 非 DOCKER_PASS

| 项 | 状态 |
| --- | --- |
| 真实 Docker create/start/exec | NOT_RUN（B3.0 不应开放） |
| Linux 隔离 | NOT_RUN |
| Baseline Inspector 真容器 | NOT_RUN |
| Migration 中途失败事务压测 | 见矩阵（有限探针 / NOT_RUN） |
| Permit/Apply 完整并发 | NOT_RUN（B3.1a） |
