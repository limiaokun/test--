# B4 Assignment 调度 — Implementation

> 日期：2026-12-05 · Agent A（Developer）  
> 基线架构：`B4_ARCHITECTURE_REVIEW.md`（用户确认后实现）  
> 状态：**已实现 V1**（不宣称 PASS / 不宣称跨进程绝对安全）

---

## 1. 交付范围

| 能力 | 实现 |
| --- | --- |
| Assignment 生命周期 | `PENDING → READY → QUEUED → RUNNING → SUCCEEDED/FAILED/CANCELLED`；失败可 `RETRY_PENDING` |
| READY 语义 | **保留**遗留含义（已绑定执行者、等待入队）；文档别名 `ASSIGNED` |
| 调度 tick | `assignment_scheduler.scheduler_tick`；orch `start` / `POST .../tick` |
| 双写入队 | DB 条件更新 READY/RETRY→QUEUED + `dispatch_attempt_id`；`delivery_id=attempt` 幂等 enqueue |
| Agent 并发 | `max_concurrent_assignments` / `running_assignment_count` 条件增减 |
| 完成回调 | `complete_assignment_from_execution`（幂等；单次释放额度；SUCCEEDED/RETRY 触发 tick） |
| Capability | 别名词表 + 绑定 agent 校验；不可分配写审计/事件 |
| Priority | `(-priority, created_at, id)`；**无 aging** |
| B3 边界 | `execution_environment.ExecutionEnvironmentProvider`（V1=local） |
| B1/B2 | 调度入队仍走 Gate；不触碰 Apply/Delivery 语义 |

---

## 2. 主要文件

| 文件 | 作用 |
| --- | --- |
| `platform/assignment_scheduler.py` | 选人、dispatch、complete、cancel、tick |
| `platform/execution_environment.py` | B3 Provider 占位 |
| `platform/db.py` / `store.py` | Assignment/Agent 扩展列；条件更新；acquire/release slot |
| `platform/runtime_adapter.py` | `dispatch_attempt_id` / `already_queued_status`；`start_ready_assignments`→tick |
| `platform/execution_runner.py` | claim→RUNNING；终态→complete 回调 |
| `queue.py` | claim 鉴权后 Assignment QUEUED→RUNNING |
| `platform/http_api.py` | `.../tick`、`GET/POST /api/assignments/{id}[/cancel]` |

---

## 3. 状态与回调契约

1. **Dispatch**：仅 `READY|RETRY_PENDING` 条件更新为 `QUEUED`；失败回滚并释放额度。  
2. **Claim**：`QUEUED → RUNNING`（条件更新；幂等）。  
3. **Complete**：仅 `RUNNING|QUEUED` → 终态/`RETRY_PENDING`；`completion_execution_id`；`concurrency_released` 0→1 后释放 slot。  
4. **禁止**后到回调覆盖已确定终态。  
5. Assignment 成功 **不**自动 Apply/Publish（B2 隔离保留）。

---

## 4. HTTP

- `POST /api/orchestrations/{id}/start` — 过渡 RUNNING 后 `scheduler_tick`  
- `POST /api/orchestrations/{id}/tick` — 运维/修复调度（不改 orch 状态机）  
- `GET /api/assignments/{id}`  
- `POST /api/assignments/{id}/cancel`  

Assignment JSON 增加 `priority` / `retry_*` / `dispatch_attempt_id` / `queue_job_id` / `status_alias` 等。

---

## 5. 测试

见 `B4_TEST_GUIDE.md`；核心套件 `tests/test_b4_assignment_scheduler.py`。

---

## 6. 明确不宣称

- 跨进程 / 多机 Queue claim 绝对安全  
- Priority aging / 防饥饿  
- Docker sandbox 生命周期（B3）  
- B4 正式验收 PASS（待独立 QA）
