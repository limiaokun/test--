# B3.1a DEF-B31A-02 / OBS-B31A-03 — QA Baseline（Agent B）

> 日期：2026-12-06  
> 角色：独立 QA  
> 产品代码修改：**无**

---

## 1. 验收对象

| 项 | 值 |
| --- | --- |
| 验收 SHA（Agent A 修复） | `86164a0d96ee7a4e731bad5d0e0654eeb0288b94` |
| Commit | `Fix DEF-B31A-02 deny audit and OBS-B31A-03 locked Apply bypass.` |
| DEF-B31A-01 缺陷祖先 | `2d2e185` — **是** |
| DEF-B31A-01 修复祖先 | `dd0d1db` — **是** |
| Worktree | `%TEMP%\b3-1a-def02-qa-86164a0` |
| HEAD | 与验收 SHA 一致 |
| 执行前 porcelain | **空** |

主仓脏工作区未用于验收。

---

## 2. 环境

| 项 | 值 |
| --- | --- |
| OS | Windows 10 · PowerShell |
| Python / pytest | 3.13.14 / 8.4.2（主仓 `.venv`） |
| DB | 真实文件 SQLite + Store / 直接查询 |
| 真实 Docker | **NOT_RUN / 不扩大结论** |

---

## 3. 变更范围（相对 `dd0d1db`）

- `integration_manager.py`：`_audit_apply_denied`、`_enforce_apply_gates`；locked 路径强制 Gate+Policy
- `artifact_gate.py` / `permit.py`：`PermitError.detail`
- Agent A 测试：`tests/test_def_b31a_02_obs03_apply_gate.py` 等

---

## 4. Agent B 本轮新增

- `tests/test_def_b31a_02_obs03_independent_qa.py`
- `docs/research/B3_1A_DEF02_OBS03_QA_*.md/json`
