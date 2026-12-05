# B4 Assignment 调度 — Test Guide

> 日期：2026-12-05

## 1. 自动化套件

```bash
.venv/Scripts/python.exe -m pytest tests/test_b4_assignment_scheduler.py -q
```

| 用例 | 覆盖 |
| --- | --- |
| `test_capability_alias_match` | 能力别名匹配 |
| `test_dispatch_ready_to_queued` | READY→QUEUED、slot 占用、BUSY |
| `test_claim_moves_queued_to_running` | claim 幂等 |
| `test_complete_assignment_idempotent_and_releases_slot` | 完成回调 + 单次释放 |
| `test_dependency_blocks_until_upstream_succeeds` | 依赖阻塞与自动接力 |
| `test_concurrent_tick_no_double_enqueue` | 并发 tick 单次入队 |
| `test_cancel_assignment_releases_slot` | 取消释放额度 |
| `test_disabled_agent_not_selected` | DISABLED 不可选 |
| `test_http_tick_and_assignment_get_cancel` | tick / GET / cancel API |
| `test_retry_pending_on_failure_under_max_retries` | 失败→RETRY_PENDING |

相关回归：

```bash
.venv/Scripts/python.exe -m pytest \
  tests/test_platform_runtime_adapter.py \
  tests/test_platform_orchestrations.py \
  tests/test_platform_policy_execution_gate.py \
  tests/test_b2_patch_delivery_gate.py \
  tests/test_b2_1_isolation_gate.py -q
```

## 2. 手工冒烟（可选）

1. 创建 plan + orchestration，绑定仓库。  
2. `POST /api/orchestrations/{id}/start` → assignments=`QUEUED`，executions=`QUEUED`。  
3. 跑 worker / local sandbox → assignment=`RUNNING`→`SUCCEEDED`。  
4. 有依赖的下游应被 tick 入队。  
5. `POST /api/assignments/{id}/cancel` 释放 agent 额度。

## 3. 验收注意

- 不把「文件队列单进程锁」当作跨进程证明。  
- 不把 Priority 排序当作防饥饿。  
- B1 Gate / B2 Apply 路径不得因 B4 绕过。
