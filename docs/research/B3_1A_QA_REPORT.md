# B3.1a Docker Sandbox — 独立 QA 报告

> 角色：Agent B（独立 QA）  
> 日期：2026-12-06  
> 产品代码修改：**无**  
> 验收 SHA：`2d2e1856ef2816998bc36ba2ae6dd467ed48a9f1`  
> B3.0 基线：`05cfd793ece7fcd2ba556f1ac0975045fb39571c`  
> 配套：[`B3_1A_QA_BASELINE.md`](./B3_1A_QA_BASELINE.md) · [`B3_1A_QA_MATRIX.json`](./B3_1A_QA_MATRIX.json)

---

## 最终验收结论

**CONDITIONAL PASS**

干净 Worktree 检出 `2d2e185` 后：Permit `BEGIN IMMEDIATE`、Acquire×Reclaim 交错线性化、Claim 单 Runtime、Workspace Agent/Apply 互斥（含真实临时文件证据）、Apply 部分失败 → DIRTY、Baseline 结构化门禁、Dispatcher fence、Migration、工具关闭与全量回归均有**真实执行证据**。  
B1/B2/B2.1/B4/P0/B3.0/B3.1a 合计 **138 passed / 0 failed**。

条件：

1. **无 DOCKER_PASS**：真实容器生命周期 / live inspect / Linux 隔离仍关闭。  
2. **DEF-B31A-01（High）**：`apply_integration_patches` 默认 `enforce_b3_artifact_gate=False`，正式 Apply 入口可绕过 B3 三元组校验；门禁函数本身 PASSED，默认接线未强制。  
3. **DDL Migration 中途整库原子回滚**：探针已执行；SQLite DDL 行为环境依赖，Known Limitations §42 仍成立。  
4. Baseline 使用**受控结构化证据**（非 live Docker inspect）——记为 PASSED（逻辑），**非** DOCKER_PASS。  
5. Outbox/Dispatcher **不**解决 B4 文件 Queue 跨进程 claim。

未将 Agent A 自测直接记为通过；独立套件 `tests/test_b3_1a_independent_qa.py` 另行执行（21 tests）。未改产品代码；未启动 B3.1b。

---

## 1. 执行环境

| 项 | 值 |
| --- | --- |
| Worktree | `%TEMP%\b3-1a-qa-2d2e185` |
| HEAD | `2d2e1856ef2816998bc36ba2ae6dd467ed48a9f1` |
| 起始 porcelain | 空 |
| 结束后未跟踪 | 仅 Agent B：独立测试、Baseline、本报告、日志 |
| Python / pytest | 3.13.14 / 8.4.2 |

```text
# Worktree @ 2d2e185 ; PYTHONPATH=<worktree>
pytest tests/test_b3_1a_independent_qa.py tests/test_b3_1a_fencing.py -v --tb=short
# → 39 passed in 48.67s

pytest tests/test_b1_policy_independent_qa.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_patch_delivery_gate.py \
  tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py \
  tests/test_platform_validation_p0.py \
  tests/test_b3_0_foundation.py \
  tests/test_b3_1a_fencing.py \
  tests/test_b3_1a_independent_qa.py -v --tb=line
# → 138 passed in 248.48s
```

---

## 2. 统计

| 状态 | 矩阵项 |
| --- | ---: |
| PASSED | 28 |
| FAILED | 1 |
| BLOCKED | 0 |
| NOT_RUN | 5 |
| MOCK_PASS | 1（Baseline 受控证据，非 live Docker） |

独立 pytest：`21`（Agent B）+ Agent A `18` = **39**；全回归 **138**。

---

## 3. 分组结论

### QA-01 SQLite Permit 原子性 — PASSED

`immediate_transaction` 含 `BEGIN IMMEDIATE`；Acquire 校验与 tool_op 同事务；`tools_armed=false` / generation 错 / 非 RUNNING 拒绝且不留 tool_op；8 轮独立连接 Acquire×Reclaim 交错后 reclaim 胜出路径禁止新 Acquire；旧 Worker 不能 `SUCCEEDED` 已 FENCED 操作。

### QA-02 Tool Operations 生命周期 — PASSED

RUNNING→SUCCEEDED；Reclaim→`FENCED_ABORTED`；孤儿 attempt FK → IntegrityError；权限态与 DB 枚举一致（disarm 后不可成功提交）。

### QA-03 Attempt 唯一执行权 — PASSED

4 Worker 并发 Claim：`claims.count(True)==1` 且 `runtime_starts==1`（仅 `assert_may_start_runtime` 成功计数）；迟到 Job 不启动第二 Runtime。

### QA-04 Artifact 三元组 — FAILED（入口默认）/ 逻辑 PASSED

校验函数拒绝 missing / 非 SUCCEEDED / 旧 generation / FAILED|CANCELLED|TIMED_OUT。  
**失败项：** 真实 Apply 入口 `apply_integration_patches` 默认 **不** 强制门禁（`enforce_b3_artifact_gate=False`）。B2 Policy 回归语义未破。

### QA-05 Workspace 互斥 — PASSED

T-APL-08/09：Agent 写期间 Apply 失败；Apply 期间 Agent `acquire_permit` 失败且临时文件内容未变。同 Workspace 双 Writer 拒绝；异 Workspace 可并行；DIRTY 双拒；Lease 过期不可抢。

### QA-06 部分 Apply 崩溃 — PASSED

三文件 Workspace：改 f1/f2 后 `fail_workspace_apply` → op FAILED + Workspace DIRTY；部分内容保留；新 Apply/Agent 拒绝；`verified=False` 不可恢复；`verified=True` 才 WRITABLE。无自动回滚要求。

### QA-07 Baseline Inspector — MOCK_PASS（逻辑）/ 非 DOCKER_PASS

12 项 REQUIRED_CHECKS 齐全；客户端 `baseline_passed=true` 拒绝；缺字段/不安全字段失败；未通过不得 arm；通过后 `tools_armed=true`。证据为受控 dict，非 live 容器。

### QA-08 tools_armed 与工具关闭 — PASSED

默认 `tools_armed=false`；Docker Provider fail-closed；`UnimplementedToolExecutor` 拒绝；`platform/b3` 静态扫描无 create/start/exec/APIClient/`docker.from_env`。

### QA-09 Dispatcher / Outbox — PASSED

第二 Dispatcher 无法抢有效 Lease；交接 `fence_token` 递增；旧 token 条件更新失败；新 owner 可更新；迟到 Claim 无第二 Runtime。**未**宣称解决 B4 跨进程 Queue。

### QA-10 Migration — PASSED（数据）/ DDL 局限

全新 + 重复 + 自 B3.0 升至 1a 列齐全；数据事务注入回滚 PASSED。DDL 中途注入探针已跑：失败后可修复再升级；整库 DDL 原子回滚仍见 Known Limitations。

### QA-11 回归 — PASSED

138 passed；测试数量相对 B3.0 的 107 **增加**（含 B3.1a），非缩量宣称。

---

## 4. 缺陷与观察

| ID | 级别 | 说明 | 复现 / 建议（交 Agent A） |
| --- | --- | --- | --- |
| DEF-B31A-01 | **High** | Apply 入口默认关闭 B3 artifact gate | `inspect.signature(apply_integration_patches)` → `enforce_b3_artifact_gate` default `False`；源码仅在 flag True 时调用 `assert_artifacts_deliverable`。建议默认 True 或正式路径无旁路。 |
| OBS-B31A-01 | Info | Baseline 非 live Docker | 符合 B3.1a；B3.1b 再 DOCKER_PASS |
| OBS-B31A-02 | Info | DDL mid-fail 整库回滚仍受限 | 与 Limitations §42 一致 |

---

## 5. 变更范围审查

| 检查 | 结果 |
| --- | --- |
| 提前开放 Docker create/start/exec/kill/remove | **否**（b3 包扫描 + Provider/Interrupt fail-closed） |
| 提前开放真实 Shell / 容器文件 / 测试构建 | **否** |
| 静默 Local 回退（Docker 模式） | **否** |
| 擅自改 B1/B2/B4 授权语义 | **未观察到**（回归绿） |

---

## 6. Known Limitations 更新建议（交 Agent A，文档）

- 将 §F/§G 中仍写「Apply Claim/Lease / Permit / Baseline **未实现**」的历史条目标注为〔历史〕，并指向 B3.1a `2d2e185` 已实现部分（与 §37–39 风格一致）。  
- 追加：**正式 Apply 入口默认未强制 artifact gate**（若 Agent A 未修 DEF-B31A-01）。  
- 明确：B3.1a 独立 QA = CONDITIONAL PASS；真实 Docker = B3.1b。

---

## 7. 签收语句

**B3.1a = CONDITIONAL PASS**（Agent B，干净 Worktree @ `2d2e185`）。

等待最终复核。B1/B2/B4 既有结论**不改写**。不启动 B3.1b。
