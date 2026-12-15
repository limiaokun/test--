# DEF-B31A-01 独立复验报告（Agent B）

> 日期：2026-12-06  
> 角色：独立 QA  
> 产品代码修改：**无**  
> 原始缺陷提交：`2d2e1856ef2816998bc36ba2ae6dd467ed48a9f1`  
> **验收（修复）SHA**：`dd0d1dbb7c89ec05187e944c78607653ea8867bc`  
> 配套：[`B3_1A_DEF01_REVERIFY_MATRIX.json`](./B3_1A_DEF01_REVERIFY_MATRIX.json)

---

## 最终结论

**CONFIRMED**（针对 DEF-B31A-01：正式 Apply 默认可绕过 Artifact Gate）

干净 Worktree 复验证明：修复后正式入口**无** `enforce_b3_artifact_gate` 开关；`apply_integration_patches` **无条件**调用 `assert_artifacts_deliverable`；缺失/错误 Execution·Attempt/旧·错误 generation/非 SUCCEEDED 均拒绝；有效三元组可 Apply；HTTP `/api/integrations/{id}/apply` 同样拒绝；拒绝后 Workspace 文件无改动；B1/B2/B2.1/B4/P0/B3.0/B3.1a **无回归**（133 passed，唯一失败为复验新增 Audit 断言）。

**残留（非原 DEF 重开）：**

| ID | 级别 | 说明 |
| --- | --- | --- |
| DEF-B31A-02 | Medium | HTTP/直接 Apply 在 `artifact_gate_rejected` 时**不写** `audit_logs`（`test_rv09_reject_audit_evidence` FAILED；`new_actions=[]`） |
| OBS-B31A-03 | Info | 内部 `_apply_integration_patches_locked` 自身无 Gate；正式路径（HTTP→`apply_integration_patches`）不会直接调用它 |

未启动 B3.1b。

---

## 1. Worktree / 干净性

| 项 | 值 |
| --- | --- |
| Worktree | `%TEMP%\b3-1a-def01-qa-dd0d1db` |
| HEAD | `dd0d1dbb7c89ec05187e944c78607653ea8867bc` |
| 含缺陷祖先 `2d2e185` | 是 |
| 起始 porcelain | **空** |
| 结束后未跟踪 | 仅 Agent B 复验测试 / 报告 / 日志 |

主仓脏工作区**未**用于验收。

---

## 2. 修复前后对照

| 行为 | `2d2e185`（缺陷） | `dd0d1db`（修复） |
| --- | --- | --- |
| `enforce_b3_artifact_gate` 参数 | **存在，默认 `False`** | **已删除** |
| Gate 调用 | 仅 `if enforce_b3_artifact_gate:` | **无条件** `assert_artifacts_deliverable` |
| 正式 HTTP Apply | 可绕过（默认不传 True） | 拒绝 missing triple → 400 `artifact_gate_rejected` |
| B2 语义 | — | 回归绿；fixtures 绑定 SUCCEEDED Attempt |

---

## 3. 命令与结果

```text
# Worktree @ dd0d1db ; PYTHONPATH=<worktree>
pytest tests/test_def_b31a_01_independent_reverify.py \
       tests/test_def_b31a_01_artifact_gate.py -v --tb=line
# → 1 failed (rv09 audit), 16 passed

pytest <B1+B2+B2.1+B4+P0+B3.0+B3.1a+DEF01> -v --tb=line
# → 1 failed, 133 passed in 266.54s
# 唯一失败：test_rv09_reject_audit_evidence（复验清单项9）
# 非 B1/B2/B3 产品回归
```

环境：Windows · Python 3.13.14 · pytest 8.4.2

---

## 4. 重点复验条目

| # | 项 | 状态 | 证据 |
| --- | --- | --- | --- |
| 1 | 正式 Apply 默认不可绕过 Gate | **PASSED** | `test_rv01_*`；无 disable 参数；无条件调用 |
| 2 | 缺失三元组拒绝 | **PASSED** | `test_rv02_*` |
| 3 | 错误 Execution / Attempt 拒绝 | **PASSED** | `test_rv03_*` |
| 4 | 旧 / 错误 generation 拒绝 | **PASSED** | `test_rv04_*` |
| 5 | 非 SUCCEEDED 拒绝 | **PASSED** | `test_rv05_*` |
| 6 | 有效三元组允许 | **PASSED** | `test_rv06_*`（真实 `feat.txt` 写入） |
| 7 | 正式入口绕过路径 | **PASSED** | HTTP 仅调 public entry；无其它 platform 正式 Apply 旁路 |
| 8 | 拒绝后无 Workspace 文件修改 | **PASSED** | fingerprint 不变；`feat.txt` 不存在 |
| 9 | 拒绝后 Audit 证据 | **FAILED** | 无新增 `audit_logs`；HTTP 仅返回 JSON error |
| 10 | B2 授权 / Patch Apply 未回退 | **PASSED** | B2/B2.1 全绿 |

静态审查单独标注，不以静态替代运行时通过。

---

## 5. 绕过路径结论

- **正式路径**：`POST .../apply` → `apply_integration_patches` → Gate →（通过后）locked apply。**未发现**可默认关闭 Gate 的正式旁路。  
- **非正式 / 内部**：直接 import 调用 `_apply_integration_patches_locked` 可跳过 Gate（Python 私有函数，非 HTTP/公开 API）。记 OBS，不抵消 DEF-B31A-01 修复确认。  
- **遗留 `issue_fix_bot.patch.apply_patch` / publisher**：非 Platform Integration 正式 Apply 入口，本缺陷范围外。

---

## 6. 回归

| 套件 | 结果 |
| --- | --- |
| B1 Policy | PASSED |
| B2 / B2.1 | PASSED |
| B4 Assignment | PASSED |
| P0 Validation | PASSED |
| B3.0 foundation | PASSED |
| B3.1a fencing | PASSED |
| DEF-B31A-01 Agent A | PASSED（8） |
| Agent B reverify | 8 PASSED + **1 FAILED**（Audit） |

失败测试：`test_rv09_reject_audit_evidence` — **不属于** B1–B3 回归引入的功能回退；属修复提交**未覆盖**的 Audit 缺口。

---

## 7. 签收

**DEF-B31A-01 = CONFIRMED** @ `dd0d1db`。

交 Agent A 可选跟进：**DEF-B31A-02**（Gate 拒绝写 Audit）。不启动 B3.1b。
