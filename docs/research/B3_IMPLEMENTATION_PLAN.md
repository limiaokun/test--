# B3 Docker Sandbox — 实现计划（开发前）

> 基线：`0399299` · 状态：**待审查确认 · 禁止提前编码**  
> 配套：`B3_ARCHITECTURE_REVIEW.md`

---

## 1. 目标（与 P1 Batch 3 对齐）

1. 取消平台路径对 `sandbox=local` 的强制覆盖（或仅在 `local_only` / 显式 allow 时保留）。  
2. 每 Execution：**create → start → 容器内执行 Agent → kill/rm**。  
3. Docker 不可用且 `require_docker`：**FAILED/BLOCKED**，禁止静默 local。  
4. cancel / timeout 能杀掉真实容器进程。  
5. 不重写 B4；不绕过 B1；不自动 Merge/Deploy。

---

## 2. 建议分期（PR 切片）

| 阶段 | 内容 | 验收焦点 |
| --- | --- | --- |
| **B3.0** | 扩展 `ExecutionEnvironmentProvider` 契约；Local 实现包装现有 allocate；配置 `platform.sandbox.mode` | 契约 UT；行为与今日 local 等价 |
| **B3.1** | `DockerExecutionEnvironmentProvider`：create+**start**；`container_id` 写入 sandbox；runner 分支 `run_docker_sandbox_job` | Linux+Docker：hostname 证据文件 |
| **B3.2** | 禁止静默降级；`require_docker` / `allow_local`+审计 | 无 Docker → 明确错误码 |
| **B3.3** | cancel/timeout → `docker kill` + rm；成功/失败 reclaim 策略 | 取消后无继续写 workspace 证据 |
| **B3.4** | CI Linux job + Windows BLOCKED 文档化 | 矩阵真实 Docker vs NOT_RUN |

---

## 3. 主要改动文件（预计）

| 文件 | 改动 |
| --- | --- |
| `platform/execution_environment.py` | 扩展协议；Docker Provider |
| `platform/sandbox_manager.py` | start 容器；统一 teardown；mode 解析尊重配置 |
| `platform/execution_runner.py` | 去掉无条件强制 local；docker job 路径 |
| `platform/execution_control.py` | cancel/reclaim 保证 kill |
| `queue.py` | docker sandbox job 分支（或仍走 runner 内部分流） |
| `sandbox.py` / `config.py` | 复用 hardening；平台 mode 配置 |
| `tests/test_b3_*.py`（新建） | 见测试计划 |
| **不改** | `assignment_scheduler` 状态机核心；B1 `execution_policy` 结论语义 |

---

## 4. 配置设计

```text
platform.sandbox.mode:
  require_docker  # 生产默认意向：无 Docker → 失败
  allow_local     # 显式允许降级；必须 record_audit
  local_only      # 永不尝试 Docker（开发/无容器环境）
```

来源建议：fleet / env（如 `ISSUE_FIX_BOT_SANDBOX_MODE`），与现有 `BotConfig.sandbox` 协调：

- 平台 mode 决定「是否允许/要求 Docker」；  
- 镜像、memory、cpus、network 仍来自 `BotConfig`。

---

## 5. 时序（Docker 成功路径）

```text
1. Gate ALLOW
2. create execution row (QUEUED)
3. provider.provision:
     workspace prepare
     docker create (hardened args, no --privileged, no sock)
     docker start
     sandbox READY/RUNNING meta
4. enqueue job
5. worker claim + Gate
6. Assignment QUEUED→RUNNING
7. docker exec / SafeDockerEnvironment bound to container
8. collect artifacts on volume
9. execution SUCCEEDED/FAILED
10. B4 complete_assignment_from_execution
11. teardown per policy
```

失败：任一步 Docker API 失败 → execution 终态错误码 → 不启动 Agent；已创建容器 rm。

---

## 6. 与 Assignment 的触点（仅映射，不改调度）

- Provision 失败：execute 抛错 → dispatch rollback（已有）或 execution FAILED + complete。  
- 运行失败/超时：execution 终态 → B4 complete → RETRY_PENDING/FAILED。  
- Cancel assignment：现有 cancel + `cancel_execution` 必须杀容器。

---

## 7. 回滚与应急

- 配置切回 `local_only` 或 `allow_local`（审计）。  
- 功能 flag 保持可关；默认生产文档写明 `require_docker` 意图。  
- **不**通过捕获一切异常改跑 local。

---

## 8. 明确不做（本批）

- Kubernetes / 远程 DinD / gVisor  
- Agent 自选镜像提权  
- 自动 Merge PR / 生产部署流水线  
- 重写 B4 调度或削弱 B1  
- 把 Mock Docker 标成 E2E PASSED  

---

## 9. 确认门

审查通过本计划 + Architecture Review + Test Plan + Known Limitations 后，方可开始 **B3.0** 编码。
