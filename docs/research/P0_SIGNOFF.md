# P0 Validation Center 签收报告

> 签收日期：2026-12-05  
> 代码版本：0.1.0  
> 依据：[`P0_VALIDATION_REPORT.md`](./P0_VALIDATION_REPORT.md)（复验）、[`p0_reverify_results.json`](./p0_reverify_results.json)、[`p0_reliability_probe_results.json`](./p0_reliability_probe_results.json)、`tests/test_platform_validation_p0.py`（9 passed）  
> **签收结论：P0 CONDITIONAL PASS**（可进入 P1 准备；不以无条件 PASS 宣称）

---

## 1. 签收声明

产品书面接受以下状态更新标准：

> 运行状态与日志能够持续更新；浏览器刷新或网络中断后，可以通过服务端恢复当前运行状态和日志。

因此：

- **HTTP 1.2s 轮询**（`GET /api/validation/runs/{id}/logs?after_id=`）视为满足 P0 实时性要求。  
- **P0-012（SSE）** 不再阻断签收，记为**通信实现方案差异**（见 [`P0_RELIABILITY_GAPS.md`](./P0_RELIABILITY_GAPS.md)）。  
- 不以「已实现 SSE」描述现状。

---

## 2. 已通过验证的能力（有复验/单测证据）

| 能力 | 证据 |
| --- | --- |
| 前端默认异步入队（`sync: false`） | 复验 P0-UI-SYNC；`ValidationOverview.tsx` / `TestSuites.tsx` / `TestCases.tsx` |
| Queue / Worker 真实消费 | 复验 P0-011；`queue_job_id` + `source=validation_runner` |
| 成功用例真实执行 | 复验 P0-004；DB assertions `actual==2` |
| 失败用例真实失败 | 复验 P0-005；`TC-P0-FAIL-DEMO` → `FAILED` / `1 == 2` |
| 结果持久化 | 复验 P0-006 |
| 日志与证据 | 复验 P0-007；证据文件 + checksum |
| 协作取消状态诚实 | 复验 P0-008b；单测 `test_cancel_running_case_does_not_pass` |
| 超时状态 | 复验 P0-013；`TC-P0-TIMEOUT-DEMO` → `TIMEOUT` |
| Worker 不可用不假成功 | 复验 P0-010 |
| 顺序重复提交复用 run | 复验 P0-009；单测 `test_idempotent_duplicate_submit` |
| 环境不可用 → BLOCKED | 复验 P0-ENV；单测 `test_environment_unavailable_blocks` |
| 执行异常 → FAILED + traceback 证据 | 复验 P0-014 |
| cleanup hook 被调用 | 复验 P0-015；可靠性探针见 cleanup 标记文件 |
| 刷新后可从服务端恢复 | 复验 P0-011 / P0-08（API/DB 为真相源） |
| 单元回归绿 | `uv run pytest tests/test_platform_validation_p0.py -v` → **9 passed** |

复验核心清单：**14 / 15**（仅字面 SSE 未过，已按上节豁免）。

---

## 3. 仅有实现 / 部分验证 / 已知限制（不宣称已完全达标）

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 非协作任务硬终止 | **未达标**（探针 FAILED） | Run/Case 可标 `CANCELLED`，但线程可在取消后继续写副作用；见可靠性缺口文档 |
| 并发幂等（10 并行） | **未达标**（加压 20/20 FAILED） | 顺序双击幂等已过；并发 check-then-insert 竞态 |
| SSE | **未实现** | 轮询替代；方案差异 |
| 浏览器登录全链路截图 | **NOT_RUN** | 复验注明 Session/401；不以截图冒充后端通过 |
| Docker 真容器验证 | **NOT_RUN** | P0 范围外 |

---

## 4. 签收范围边界

**签收范围内：** Validation Center P0（套件/用例/运行/队列/日志证据/取消超时状态语义/顺序幂等/环境阻塞）。

**不在本签收内、不得写成已交付：**

- SSE  
- 非协作执行的 OS 级强杀  
- 并发原子幂等（DB 约束）  
- Requirement→Draft PR 业务 E2E（属 P1）

本阶段**未重构** Validation Center，**未开发** SSE，**未修改**无关产品模块以换签收。

---

## 5. 放行决定

| 决定 | 内容 |
| --- | --- |
| P0 | **CONDITIONAL PASS** |
| 进入 P1 准备 | **允许**（测试方案与缺口分析，见 P1 文档） |
| 进入 P1 功能开发 | **需先阅读** [`P0_RELIABILITY_GAPS.md`](./P0_RELIABILITY_GAPS.md) 与 [`P1_GAP_ANALYSIS.md`](./P1_GAP_ANALYSIS.md)；P1 启动实现前应处理或显式接受可靠性缺口 |

### 签字栏（文档签收）

- 验收标准调整（轮询可替代 SSE）：**已接受**（本任务指令）  
- 技术签收：**CONDITIONAL PASS**  
- 日期：2026-12-05
