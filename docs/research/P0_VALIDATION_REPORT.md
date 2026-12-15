# P0 Validation Center 验收报告（复验）

> 验收角色：只测不改（未修改产品代码）  
> 首轮验收：2026-12-05（不通过）  
> **复验时间：2026-12-05（本文件）**  
> 代码版本：0.1.0（复验时仓库已含 cancel/timeout/idempotency/demo/UI async 修复）  
> 原始复验机器结果：[`p0_reverify_results.json`](./p0_reverify_results.json)

---

## 0. 复验结论

**核心阻断项已清除。严格字面清单仍有 1 项未过：SSE。**

| 口径 | 结论 |
| --- | --- |
| 相对首轮（假取消 / UI 绕过 Queue / 无超时 / 无幂等 / 无失败演示） | **显著改进，致命问题已修** |
| 你原文清单「SSE 断开后可以恢复查看」 | **FAILED**（无 SSE，仅有 HTTP 轮询） |
| 「SSE **或其他**实时状态推送」（任务说明措辞） | 轮询可视为替代；实时刷新与刷新恢复 **功能上可用** |
| **验收官签收建议** | **暂不宣布无条件 P0 通过**；若产品书面接受「1.2s 轮询 = 实时推送」，则可签收 **P0 CONDITIONAL PASS** |

### 三问复验

| 风险 | 首轮 | 复验 |
| --- | --- | --- |
| 假测试 | 同步路径未见假通过 | **仍未见假通过**；断言写入 DB |
| 断链 API→Queue→Worker | UI `sync:true` 断链 | **UI 已改 `sync:false`**；隔离 Worker 消费成功 |
| 假取消 / 假证据 | run=`CANCELLED` 且 case=`PASSED` | **已修**：协作取消与硬睡眠取消均为 run/case=`CANCELLED`，`passed=0` |

---

## 1. 相对首轮的实现变化（只读确认）

| 能力 | 首轮 | 复验现状 |
| --- | --- | --- |
| 前端运行 | `sync: true` | **`sync: false`**（Overview/Suites/Cases） |
| 取消 | RUNNING 直接改库；case 仍 PASSED | **协作取消 + timeout 线程监视**；取消中不记 PASSED |
| 超时 | 仅有状态词 | **`TIMEOUT` 真实赋值** + timeout 证据 |
| 幂等 | 无 | **`find_active_run` 复用进行中 run** |
| 环境不可用 | check 桩 | **`BLOCKED` + environment_unavailable** |
| 演示套件 | 无 | **`p0_demo`**：FAIL / CANCEL / TIMEOUT |
| 单测 | 4 项且 1 红 | **`tests/test_platform_validation_p0.py` → 9 passed** |

---

## 2. 实际 API / 库表 / 启动（与首轮一致，补充点）

API 前缀仍为 `/api/validation/*`（需 Session）。  
表仍为：`test_suites` / `test_cases` / `test_environments` / `test_runs` / `test_case_runs` / `test_evidence` / `test_run_logs`。

```bash
uv run issue-fix-bot console serve --host 127.0.0.1 --port 8788 --repo-root .
uv run issue-fix-bot queue worker --repo-root . --poll-interval 2
uv run pytest tests/test_platform_validation_p0.py -v
```

新增/强化请求语义：

- 创建运行默认可异步入队；`force_new`（内部）可绕过幂等  
- 进行中重复提交返回**同一 run id**  
- `cancel`：QUEUED 立即 `CANCELLED`+job `dead`；RUNNING 只打 `cancel_requested`，由 runner 收尾  

---

## 3. 复验执行矩阵

状态：PASSED / FAILED / BLOCKED / NOT_RUN

### 3.1 核心 15 项

| ID | 项 | 结果 | 证据 |
| --- | --- | --- | --- |
| P0-001 | 概览加载 | **PASSED** | `total_cases=7`，smoke=`NOT_RUN`，含 `p0_demo` |
| P0-002 | 套件列表 | **PASSED** | `smoke` + `p0_demo` |
| P0-003 | 用例详情/空历史 | **PASSED** | history=`[]` |
| P0-004 | 成功真实执行 | **PASSED** | `trun_ed826152…`，assertion actual=2，duration_ms=25 |
| P0-005 | 失败真实执行 | **PASSED** | `TC-P0-FAIL-DEMO` → FAILED，`1 == 2` |
| P0-006 | 持久化 | **PASSED** | 两次 GET 时间戳一致 |
| P0-007 | 日志与证据 | **PASSED** | smoke-marker 文件存在 |
| P0-008 | 取消真正有效 | **PASSED** | 见 §4 |
| P0-009 | 重复提交防护 | **PASSED** | 两次 enqueue 同一 `trun_e16dc3…` |
| P0-010 | Worker 不可用不假成功 | **PASSED** | 保持 `QUEUED` |
| P0-011 | 刷新恢复 + Worker | **PASSED** | job `…e6605` → `succeeded`，run=`PASSED` |
| P0-012 | SSE 断线重连 | **FAILED** | 无 `EventSource` / `text/event-stream`；仅轮询 |
| P0-013 | 超时 | **PASSED** | `TC-P0-TIMEOUT-DEMO` → run/case=`TIMEOUT` |
| P0-014 | 执行异常 | **PASSED** | traceback 证据含 `RuntimeError` |
| P0-015 | 资源清理 | **PASSED** | cancel/timeout 路径调用 `cleanup()`；证据落盘 |

**核心：14 / 15 PASSED；未过：P0-012**

### 3.2 扩展项

| ID | 项 | 结果 |
| --- | --- | --- |
| P0-008a | QUEUED 取消 + job dead | PASSED |
| P0-008b | 协作式 RUNNING 取消 | PASSED（case=`CANCELLED`，`passed=0`） |
| P0-008c | 硬 `time.sleep` 非协作取消 | PASSED（0.31s 返回；DB 非 PASSED；后台线程可能仍短暂存活） |
| P0-ENV | 环境 UNAVAILABLE → BLOCKED | PASSED |
| P0-404 | 用例不存在 | PASSED |
| P0-UI-SYNC | 前端默认 Queue | PASSED（`sync: false`） |
| P0-RUNS | 运行列表 API | PASSED |
| UT | `test_platform_validation_p0.py` | **9 passed** |

### 3.3 异常表映射

| 编号 | 场景 | 复验 |
| --- | --- | --- |
| P0-06 | 重复点击 | **PASSED**（后端幂等） |
| P0-07 | Worker 停止后提交 | **PASSED** |
| P0-08 | 执行中刷新 | **PASSED**（API/DB） |
| P0-09 | SSE 断开 | **FAILED**（无 SSE；轮询可恢复） |
| P0-10 | 用例不存在 | **PASSED** |
| P0-11 | 环境不可用 | **PASSED** → BLOCKED |
| P0-12 | 超时 | **PASSED** |
| P0-13 | 执行器异常 | **PASSED** |
| P0-14 | 完成后刷新不变 | **PASSED** |

---

## 4. 取消复验细节（首轮否决项）

### 4.1 协作取消（官方 demo）

```
mid=RUNNING + cancel_requested
final=CANCELLED
case=CANCELLED
summary={'passed': 0, 'cancelled': 1, ...}
```

**不再出现**「run=CANCELLED 且 case=PASSED」。

### 4.2 硬睡眠非协作

审计注入 `time.sleep(8)`（不调用 `check_cancelled`）：

- runner **约 0.31s** 返回  
- DB：run/case = `CANCELLED`  
- 说明：外层 0.2s 轮询取消标志，可及时记结果；`ThreadPoolExecutor(shutdown wait=False)` **不保证** OS 线程瞬时消亡。  
- 对验收「不能过一会儿又变成 PASSED」：**通过**  
- 对极严「进程内线程必须立刻被杀」：仍有残余风险，记为**已知限制**，不单独否决（因官方 demo 为协作式，且状态不再造假）

---

## 5. Queue / Worker / DB

| 检查 | 结果 |
| --- | --- |
| UI 默认入队 | 是（`sync:false`） |
| `queue_job_id` + `source=validation_runner` | 是 |
| `process_one_job` 真实消费 | 是 |
| 无 worker 不假成功 | 是 |
| QUEUED 取消 → job `dead` | 是 |
| 成功/失败/超时/取消写入 test_* | 是 |
| 证据 checksum/文件 | 是 |

---

## 6. 前端

| 检查 | 结果 |
| --- | --- |
| 默认异步运行 | **通过** |
| 运行中状态/日志 | **1.2s 轮询**（非 SSE） |
| 空状态 | 有，不虚构成功 |
| 浏览器登录黑盒截图 | 本轮仍未做（API 层已覆盖功能） |

---

## 7. 仍未通过 / 残留风险

1. **无 SSE**（P0-012）— 字面清单未过；轮询可替代实时需求。  
2. **非协作阻塞调用**：取消后后台线程可能短暂残留（状态不会改回 PASSED）。  
3. **浏览器端到端截图未补** — 不阻断 API/Runner 结论，但交付给人工 review 时建议补登录后截图。  
4. 本机若仍跑旧 console 进程，需**重启 console + worker** 才能加载新前端/后端行为。

---

## 8. 未能执行

| 项 | 原因 |
| --- | --- |
| 登录后浏览器点选全链路截图 | Session/401；本轮以 API+DB+Worker 为准 |
| Docker 真容器 | P0 范围外 |

---

## 9. 最终签收栏

### 进度

# **14 / 15**（仅 SSE 字面项未过）

### 分类勾选

**页面功能**

- [x] 验证概览正常加载  
- [x] 测试套件和用例正常展示  
- [x] 测试运行详情正常展示（API；UI 为轮询）

**执行功能**

- [x] 成功用例真实执行并通过  
- [x] 失败用例真实执行并失败  
- [x] 测试结果持久化  
- [x] 测试日志和证据可查看  

**异常处理**

- [x] 取消测试不再假 PASSED（协作+硬睡眠状态正确）  
- [x] Worker 不可用时不假成功  
- [x] 重复提交有防护  
- [x] 超时和异常有明确状态  

**运行可靠性**

- [x] 刷新页面可以恢复运行状态  
- [ ] SSE 断开后可以恢复查看（**无 SSE**；轮询+刷新可恢复）  
- [x] 测试资源能够按策略清理（基本）

### 结论句

**不宣布无条件 P0 PASS。**  
产品已书面接受「HTTP 轮询可替代 SSE」→ 已升级为 **P0 CONDITIONAL PASS**（见 [`P0_SIGNOFF.md`](./P0_SIGNOFF.md)）；P0-012 记为通信方案差异。可靠性附带缺口见 [`P0_RELIABILITY_GAPS.md`](./P0_RELIABILITY_GAPS.md)。

---

## 附录：复验命令与产物

```text
uv run pytest tests/test_platform_validation_p0.py -v
# → 9 passed

# 独立复验脚本输出：
docs/research/p0_reverify_results.json
# CORE 14 / 15 NOT_PASSED ['P0-012']
```

首轮报告结论（假取消等）已被本复验**推翻为已修复**；请以本文件为准。
