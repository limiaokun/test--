# B3.0 Docker Sandbox — 独立 QA 报告

> 角色：Agent B（独立 QA）  
> 日期：2026-12-06  
> 产品代码修改：**无**  
> 验收 SHA：`05cfd793ece7fcd2ba556f1ac0975045fb39571c`  
> 基线：`0399299a149b2c083d98b8856436b559720cac6e`  
> 配套：[`B3_0_QA_BASELINE.md`](./B3_0_QA_BASELINE.md) · [`B3_0_QA_MATRIX.json`](./B3_0_QA_MATRIX.json)

---

## 最终验收结论

**CONDITIONAL PASS**

独立 Worktree 干净检出 `05cfd79` 后：B3.0 foundation（Migration / Attempt·ToolOps / Outbox·Dispatcher schema / Workspace↔Apply 状态分离 / Provider fail-closed / ToolExecutor 契约 / 范围审查）均有**真实执行证据**通过；B1/B2/B2.1/B4/P0 回归 **107 passed / 0 failed**。未发现 Critical / High 运行时缺陷。

条件：

1. **仅 foundation**：不宣称真实 Docker 生命周期、Linux 隔离、Permit/Apply 并发互斥已验收。  
2. **Outbox ≠ 跨进程 Queue 安全** — 不得扩展解读。  
3. **Migration 中途失败事务**：本轮 **NOT_RUN**（无崩溃注入）。  
4. **文档 OBS**：`B3_KNOWN_LIMITATIONS.md` §E 仍写「不启动 B3.0」，与实现矛盾（文档问题，交 Agent A 修订，非本轮代码修复）。  
5. 遗留 `sandbox_manager` Docker 辅助仍在树中，但 **B3 Provider 路径 fail-closed 且未接线真实工具**。

未将 Agent A 自测直接记为独立通过；独立套件 `tests/test_b3_0_independent_qa.py` 另行执行。

---

## 1. 执行环境

| 项 | 值 |
| --- | --- |
| Worktree | `%TEMP%\b3-0-qa-05cfd79` |
| HEAD | `05cfd793ece7fcd2ba556f1ac0975045fb39571c` |
| 起始 porcelain | 空 |
| Python / pytest | 3.13.14 / 8.4.2 |

```text
pytest tests/test_b3_0_foundation.py tests/test_b3_0_independent_qa.py -v --tb=line
# → 26 passed

pytest tests/test_b1_policy_independent_qa.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b2_independent_qa.py \
  tests/test_b2_1_independent_qa.py \
  tests/test_b2_1_isolation_gate.py \
  tests/test_b4_assignment_independent_qa.py \
  tests/test_b4_assignment_concurrency.py \
  tests/test_b4_assignment_policy_isolation.py \
  tests/test_platform_validation_p0.py \
  tests/test_b3_0_foundation.py \
  tests/test_b3_0_independent_qa.py -v --tb=line
# → 107 passed in 200.48s
```

---

## 2. 统计

| 状态 | 数量（矩阵项） |
| --- | ---: |
| PASSED | 22 |
| FAILED | 0 |
| BLOCKED | 0 |
| NOT_RUN | 6 |
| MOCK_PASS | 0（未用 Mock 冒充 Docker） |

独立可执行：`11`（Agent B）+ `15`（Agent A 交叉对照）= **26 passed**。

---

## 3. 分组结论

### QA-01 Migration

全新 DB / 重复 Migration / 从去 B3 表后升级且保留 `agent_executions`：**PASSED**。  
Outbox `idempotency_key` **数据库 UNIQUE**、`workspace_key` **PRIMARY KEY**、Attempt `(execution_id, attempt_generation)` **UNIQUE**：**PASSED**。  
中途失败事务：**NOT_RUN**。

### QA-02 Attempt / Tool Operations

字段齐全；Tool Op 关联 attempt + generation + workspace_key；孤儿 attempt FK → IntegrityError；重复 generation 拒绝：**PASSED**。

### QA-03 Outbox / Dispatcher

DB 级幂等键；`fence_token` 默认 0、递增；条件更新在错误 fence 下失败：**PASSED**。  
未宣称解决 File Queue 跨进程 claim。

### QA-04 Workspace / Apply

`finish_apply_operation` **不**改 `workspace.status`；Apply FAILED 后 Workspace 仍为 APPLYING（非自动 WRITABLE）：**PASSED**。完整互斥：**NOT_RUN**（B3.1a）。

### QA-05 Provider

Local 可用；Docker `ensure_ready`/`resolve` → `DockerEnvironmentNotReady`；非法 mode 拒绝；无静默 Local 回退：**PASSED**。

### QA-06 ToolExecutor 契约

Request 含 attempt_id / generation / workspace_key；`UnimplementedToolExecutor` 拒绝 shell 等且 `tools_open=False`：**PASSED**。运行时 Permit：**NOT_RUN**。

### QA-07 范围与回归

`platform/b3` 无 Docker SDK/CLI 生命周期调用；无默认真 Docker 执行：**PASSED**。  
B1/B2/B2.1/B4/P0：**无回退（107 passed）**。

---

## 4. 缺陷清单

**无 Critical / High / Medium 缺陷。**

| ID | 级别 | 说明 | 建议（交 Agent A） |
| --- | --- | --- | --- |
| OBS-B30-01 | Low | Known Limitations §E 仍写不启动 B3.0 | 文档修订，标明 B3.0 foundation 已合入 |
| OBS-B30-02 | Info | 遗留 sandbox_manager Docker 辅助并存 | 保持与 B3 Provider 隔离；后续阶段统一 |

---

## 5. 变更范围审查

| 检查 | 结果 |
| --- | --- |
| B3.0 提前开放 Docker create/start | **否**（placeholder fail-closed） |
| 提前开放真实 Shell / 容器文件 / 测试构建 | **否**（UnimplementedToolExecutor） |
| 擅自修改 B1/B2/B4 授权语义 | **未观察到**（回归绿） |
| 未授权 Local 回退（Docker 模式） | **否** |

真实容器生命周期 / Linux 隔离：**NOT_RUN**（符合 B3.0；不得记 DOCKER_PASS）。

---

## 6. 未解决问题 / 后续

- 文档 §E 与实现不一致（OBS）。  
- Migration 崩溃注入未测。  
- B3.1a：Permit、Apply↔Write 互斥、真实 Outbox 投递。  
- **不**开始 B3.1a（本 Agent）。

---

## 7. 签收语句

**B3.0 = CONDITIONAL PASS**（Agent B，干净 Worktree @ `05cfd79`）。

等待最终复核；失败项无；条件见上。B1/B2/B4 既有结论**不改写**。
