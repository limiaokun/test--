# P1 端到端验证方案（设计稿）

> 日期：2026-12-05  
> 性质：**测试方案设计**；本阶段**不实现** P1 功能、不降低断言。  
> 依赖：[`P1_GAP_ANALYSIS.md`](./P1_GAP_ANALYSIS.md)、[`SOURCE_CODE_VERIFICATION.md`](./SOURCE_CODE_VERIFICATION.md)、[`P0_SIGNOFF.md`](./P0_SIGNOFF.md)

---

## 1. 目标

验证业务链：

```text
Requirement → Project Context → Development Plan → Policy
  → Orchestration → Agent Execution → Patch Artifact
  → Integration → Quality Check → Draft PR
```

每一跳必须证明：

1. **真实调用**对应业务模块（不是只改 status）  
2. 产生**可追溯**的 DB 行 / 文件证据  
3. 失败与绕过路径有**负向断言**

状态枚举：`PASSED` / `FAILED` / `BLOCKED` / `NOT_RUN`  
未实际执行的用例在报告中必须标 **NOT_RUN**，不得写成已通过。

---

## 2. 环境与夹具

| 项 | 要求 |
| --- | --- |
| 平台 DB | 隔离临时 SQLite（禁止污染本机 console 库） |
| Queue Worker | 真实进程；断言 job `pending→succeeded/failed` |
| 模型 | 无 Key 时仅允许标记 `BLOCKED` 或走 collect-only 负向用例；**不得**把 collect-only 算作「Agent 真实修复 PASSED」 |
| GitHub Publish | 正式 PR 需 token；无凭证时 `NOT_RUN` 或仅 dry_run 并在报告标明 |
| OS | Windows 上 Docker 隔离用例预期 `BLOCKED`/`FAILED`（平台强制 local）— 断言要反映真相，不降级 |

建议命令骨架：

```bash
uv run issue-fix-bot console serve --host 127.0.0.1 --port 8788 --repo-root <fixture>
uv run issue-fix-bot queue worker --repo-root <fixture> --poll-interval 2
uv run pytest tests/test_platform_p1_e2e.py -v   # 待新增；当前不存在
```

---

## 3. 链路用例（主路径）

### P1-E2E-001 Requirement 创建并落库

- **动作：** `POST /api/requirements`  
- **断言：** `requirements` 行存在；id 可被后续引用  
- **证据：** SQL + API GET  
- **当前：** 方案就绪；执行 **NOT_RUN**（本阶段）

### P1-E2E-002 Context 扫描与确认

- **动作：** scan → confirm context version  
- **断言：** `context_versions` 状态确认；含文件/符号摘要非空  
- **负向：** 未 confirm 时若产品要求禁止建高风险 Plan，应 4xx（若代码未强制 → 记 GAP，断言按目标失败）

### P1-E2E-003 Plan + Policy（低风险 ALLOW）

- **动作：** 创建低风险 Plan（`auto_policy`）  
- **断言：** `policy_decision=ALLOW`，`status=READY`；无 PENDING decision  
- **证据：** `development_plans` 行

### P1-E2E-004 Plan + Policy（高风险 REQUIRE_APPROVAL）

- **动作：** 高风险 Plan  
- **断言：** `AWAITING_APPROVAL` + `decisions` PENDING  
- **负向 P1-E2E-004b：** 未批准时 `POST /api/orchestrations` → `plan_not_executable`

### P1-E2E-005 Decision 批准后可编排

- **动作：** `resolve_decision(APPROVED)` → create orchestration → start  
- **断言：** assignments 存在；READY 者入队；`agent_executions` / queue job 出现  
- **证据：** `orchestration_runs` / `orchestration_assignments` / `queue` job payload

### P1-E2E-006 Policy 旁路负向（必须失败才算产品达标）

- **动作：** 高风险未批时直接 `POST /api/agents/instances/{id}/execute`  
- **目标断言（P1 修复后）：** 403/409 且不入队  
- **当前代码预期：** 仍可入队 → 本用例在**修复前**应报 **FAILED（缺口确认）**，修复后转 PASSED  
- **禁止：** 为让 CI 绿而删除本负向断言

### P1-E2E-007 Agent 隔离

- **动作：** start orchestration 后检查 sandbox  
- **断言（目标）：** 命令在独立容器内执行（`docker exec` / 容器内 PID 证据）  
- **当前代码预期：** workspace 隔离有、容器执行无 → **FAILED** 直至修复  
- **Windows：** 可标 `BLOCKED`（环境不支持）但不得标 PASSED

### P1-E2E-008 真实 Patch Artifact

- **动作：** Agent 成功后检查 task artifact `kind=patch` 文件非空且为合法 diff  
- **断言：** collect 后 patch 关联真实文件；apply notes=`applied_from_artifact`  
- **负向 P1-E2E-008b：** 无 artifact 时 apply **不得** `APPLIED`（目标）；当前 path_plan → 修复前 **FAILED**

### P1-E2E-009 Quality 门

- **动作：** 配置 `test_command` 后 quality  
- **断言：** 失败则不得 publish；无命令时行为需产品定义（SKIPPED 须在报告标明，不得当质量通过）

### P1-E2E-010 Draft PR 门禁

- **动作：** deliver → publish（dry_run 与非 dry_run 分列）  
- **目标断言：** 无 `applied_from_artifact` 时 **禁止** `ready_for_draft_pr` / publish  
- **当前：** 允许 path_plan → 修复前 **FAILED**  
- **无 GitHub token：** 正式 publish **NOT_RUN**

### P1-E2E-011 Assignment 回写与依赖调度

- **动作：** 两任务 A→B（B depends_on A）  
- **断言：** A execution SUCCEEDED 后 assignment A=`SUCCEEDED`；B 自动变 READY 并入队  
- **当前：** 回写缺失 → 修复前 **FAILED**

### P1-E2E-012 Workflow 不得空转冒充执行

- **动作：** 仅 `workflow advance` 循环到 SUCCEEDED，**不**调 orch/integration  
- **断言（目标）：** agent/quality/delivery 步骤 advance 应触发真实副作用，或产品文档标明「进度板」且 E2E **不**把 Workflow 当作主控  
- **当前：** 无副作用 → 若以主控标准验收则 **FAILED**

---

## 4. 数据与证据核对清单（每条 E2E 跑完必查）

```sql
-- 按实际 ID 替换
SELECT id, status, policy_decision FROM development_plans WHERE id=?;
SELECT id, status FROM decisions WHERE plan_id=?;
SELECT id, status FROM orchestration_runs WHERE id=?;
SELECT id, status, depends_on FROM orchestration_assignments WHERE run_id=?;
SELECT id, status, sandbox_id FROM agent_executions WHERE orchestration_run_id=?;
SELECT id, status, notes FROM integration_patches WHERE integration_run_id=?;
SELECT id, status, ready_for_draft_pr FROM delivery_records WHERE id=?;
SELECT id, status FROM workflow_steps WHERE run_id=?;
```

文件证据：

- `.issue-fix-bot/sandboxes/{execution_id}/workspace`  
- task artifact `changes.patch`（或项目约定路径）  
- publish 返回的 `pull_request_url` / dry_run `changed_files`

---

## 5. 与 P0 附带可靠性项的衔接

| ID | 项 | 纳入 P1 回归 |
| --- | --- | --- |
| REL-CANCEL-NONCOOP | 非协作取消仍写副作用 | 是（Agent/Validation 执行器） |
| REL-IDEMPOTENCY-CONCURRENT-10 | 10 并行幂等 | 是（Validation；Orch start 亦可仿） |

探针：`scripts/p0_reliability_probe.py` — P1 应升级为正式 pytest，**不得**降断言。

---

## 6. 退出标准（P1 E2E 签收建议）

**最低可宣布「业务 E2E 有条件通过」：**

1. P1-E2E-004b、006（旁路）在修复后 **PASSED**  
2. P1-E2E-008 / 010 禁止假 patch 进 Draft PR **PASSED**  
3. P1-E2E-011 依赖自动调度 **PASSED**  
4. P1-E2E-007 在目标 OS 上隔离 **PASSED** 或产品书面接受 local-only 并改标准  

**Workflow：** 要么 012 按主控 PASSED，要么书面降级为进度板且主路径不依赖 advance。

当前（本设计日）：上表用例均为方案态，执行状态统一视为 **NOT_RUN**（缺口分析结论除外，那些是代码审查 **FAILED 预期**，不是 E2E 已跑）。

---

## 7. 明确不做（本设计阶段）

- 不实现 SSE  
- 不重写 Validation Center  
- 不修改无关产品代码「先绿再说」  
- 不把 dry_run / path_plan / collect-only 描述成真实修复与真实 PR
