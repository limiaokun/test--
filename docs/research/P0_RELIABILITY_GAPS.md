# P0 可靠性缺口（签收附带）

> 日期：2026-12-05  
> 角色：验证与记录（本文件描述的产品代码缺口**未在本阶段修复**）  
> 探针脚本：`scripts/p0_reliability_probe.py`  
> 机器结果：[`p0_reliability_probe_results.json`](./p0_reliability_probe_results.json)

---

## 0. 分类说明

| 标签 | 含义 |
| --- | --- |
| VERIFIED_PASS | 有复验/单测/探针通过证据 |
| VERIFIED_FAIL | 已实测失败（非猜测） |
| CODE_ONLY | 代码存在但本阶段未单独加压验证 |
| NOT_RUN | 未执行 |
| P1_MUST | P1 必须处理或书面接受风险 |

---

## 1. 非协作任务取消（REL-CANCEL-NONCOOP）

### 1.1 实测结果 — **VERIFIED_FAIL**

探针注册 `TC-PROBE-HARD-SLEEP`：`time.sleep(3)` **不调用** `check_cancelled`，睡眠结束后写入 `late_side_effect.txt`。

| 观察 | 值 |
| --- | --- |
| cancel API 瞬时 status | `RUNNING` + `cancel_requested=true`（正确：不假立刻终态） |
| runner 返回耗时 | ~0.315s |
| 最终 run/case | `CANCELLED` / `CANCELLED` |
| `summary.passed` | `0` |
| 取消后副作用文件 | **存在** `late_side_effect.txt` |
| cleanup 标记 | **存在** `cleanup_called.txt`（与执行线程可能并发） |

结论拆分：

1. **状态诚实（P0 签收已覆盖）：** 不会把取消记成 PASSED。  
2. **执行未真正停止（本缺口）：** `ThreadPoolExecutor.shutdown(wait=False)` 不能终止已在跑的 Python 线程；硬阻塞调用会继续跑完并产生副作用。  
3. **cleanup 竞态：** runner 在外层捕获 `ValidationCancelled` 后调用 `executor.cleanup(context)`，而 worker 线程可能仍在 `execute()` 中访问同一 `evidence_dir`。

### 1.2 代码位置

- `issue_fix_bot/platform/validation/runner.py` · `_run_with_timeout`  
  - 轮询 `is_cancelled()` / `FuturesTimeout` 后 `pool.shutdown(wait=False, cancel_futures=True)`  
  - `cancel_futures` **不能**打断已开始的 `fn`  
- 同文件 · `_execute_one_case`：取消路径上 `cleanup(context)` 与后台 `execute` 无互斥锁  
- 协作路径（官方 demo）依赖 `CaseContext.check_cancelled()` — **仅协作任务有效**

### 1.3 Timeout 同类模型

超时同样依赖线程监视 + `shutdown(wait=False)`。`TIMEOUT` 写入 DB 后，睡眠线程仍可能继续至结束。  
复验已证明**状态**为 `TIMEOUT`；**未证明**超时后无后续 IO 副作用（与取消同构）。标记：超时副作用 **CODE_ONLY / 同模型推断**，非第二次独立探针。

### 1.4 P1 改进方向（方案记录，未实现）

当前进程内线程模型**无法安全强杀**非协作任务。建议 P1：

1. **独立子进程**执行 case：`multiprocessing` / `subprocess`；cancel/timeout → `terminate()`/`kill()`，再 `join`，最后 cleanup。  
2. **或 Docker 容器**执行：cancel → `docker kill` + 卷清理；与平台 Agent sandbox 目标对齐。  
3. cleanup 仅在进程/容器确认退出后执行；禁止与 execute 并发。  
4. 副作用目录按 run/case 隔离，取消后只读归档、拒绝继续写入（可选防护）。

**P1_MUST：** 若 Validation / Agent 执行会出现不可协作的长阻塞或外部副作用，必须上进程/容器终止，不能继续仅靠改 DB 状态。

---

## 2. 并发幂等（REL-IDEMPOTENCY-CONCURRENT-10）

### 2.1 分层结果

| 场景 | 结果 | 证据 |
| --- | --- | --- |
| 顺序两次提交 | **VERIFIED_PASS** | 复验 P0-009；`test_idempotent_duplicate_submit` |
| 单次 10 并行（偶然） | 曾 PASSED 一次 | `p0_reliability_probe_results` 首轮 |
| 加压 20×（每次 10 并行） | **VERIFIED_FAIL：0 pass / 20 fail** | 同脚本加压；最多一次冒出 5 个不同 `trun_*` |

严格标准（均需满足）：

- 10 个请求返回**同一个** Run ID  
- DB 中该 suite 仅 **1** 条有效运行行  
- **不依赖**前端 `busy`

实测加压：**不满足**。

### 2.2 根因（代码）

`create_and_enqueue_run`：

1. `find_active_run(...)` 查询  
2. 若无则 `create_run` 插入  

无事务包裹、无 `BEGIN IMMEDIATE`、`test_runs` **无**「同一 tenant+scope 仅一条 QUEUED/RUNNING」的部分唯一索引（见 `issue_fix_bot/platform/db.py` 表定义）。

属于典型 **TOCTOU / check-then-insert** 竞态。

### 2.3 P1 改进方向（方案记录，未实现）

**P1_MUST：**

1. SQLite：`BEGIN IMMEDIATE` + 再次 `find_active_run` + insert；或  
2. 唯一约束 / 唯一索引（如生成 `idempotency_key` 列：`tenant_id|run_type|suite_id|case_id|ACTIVE`，完成时清空）；或  
3. 应用层互斥锁（单进程有效，多 worker 不够）。

推荐 **DB 原子约束 + 事务**，不依赖前端。

---

## 3. 通信方案差异（P0-012）

| 项 | 状态 |
| --- | --- |
| SSE / EventSource | **未实现**（复验 FAILED） |
| HTTP 轮询 1.2s + `after_id` | **VERIFIED_PASS**（功能可用） |
| 刷新后服务端恢复 | **VERIFIED_PASS**（API/DB） |

签收已接受轮询。若产品后续要求真推送，单列通信迭代，**不回溯否决 P0 CONDITIONAL PASS**。

---

## 4. 其他已知限制

| 项 | 标签 | 说明 |
| --- | --- | --- |
| 浏览器登录黑盒截图 | NOT_RUN | 复验受 Session/401 限制 |
| Docker 容器跑 Validation case | NOT_RUN | P0 未要求 |
| `force_new` 绕过幂等 | CODE_ONLY | 内部/测试用途；勿对用户默认开放无审计入口 |
| 成功后 sandbox/工作区保留 | CODE_ONLY（平台 Agent 路径） | 属平台执行缺口，非 Validation 表；见 P1 缺口分析 |

---

## 5. P1 必须处理清单（可靠性）

1. **非协作取消/超时强终止**（进程或容器）+ cleanup 与执行互斥。  
2. **并发创建运行的原子幂等**（事务或唯一约束）。  
3. （可选）将并发幂等与非协作取消纳入 CI，断言不得降级。

**不在本文件要求立刻改码；签收附带跟踪。**
