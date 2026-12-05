# B3 Docker Sandbox — 架构梳理（开发前）

> 日期：2026-12-05 · Agent A（Developer）  
> 基线 Commit：`0399299a149b2c083d98b8856436b559720cac6e`  
> 性质：**只读梳理** — 禁止宣称 B3 已实现；**确认前不得编码**。  
> 依据：`P1_IMPLEMENTATION_PLAN.md` Batch 3、`execution_environment.py`、`sandbox_manager.py`、`sandbox.py`、`execution_runner.py`、`execution_control.py`、B1/B4 归档边界。

---

## 1. 现状链路（平台路径）

```text
B4 scheduler_tick / execute_agent_instance
  → B1 assert_execution_allowed（入队前 Gate）
  → allocate_sandbox_for_execution
       · prepare_execution_workspace（宿主机独立 git worktree/clone）
       · resolve_platform_sandbox_mode()  # Windows 或无 Docker → "local"
       · 可选 docker create … sleep infinity（常不 start）
       · 写 sandbox_instances + hardening.container_id
  → queue.enqueue（payload: sandbox_id, sandbox_workspace, agent_execution_id, …）
  → Worker process_one_job
       · B1 claim-time authorize_platform_job_payload
       · B4 mark_assignment_started_on_claim（若有 assignment_id）
       · run_local_sandbox_job
            · build_platform_run_context → **强制 config.sandbox="local"**
            · run_agent 在宿主机 workspace 上执行
            · complete_assignment_from_execution（B4）
```

结论：平台路径今天是「独立 Workspace +（偶发）预创建未启动容器 + **强制 Local Agent**」。CLI `BotConfig.sandbox=docker` 可走 `SafeDockerEnvironment`，与平台 Worker **脱节**。

---

## 2. `ExecutionEnvironmentProvider` 与 Local Provider

| 项 | 现状 |
| --- | --- |
| 位置 | `issue_fix_bot/platform/execution_environment.py`（B4 占位） |
| 协议 | `resolve(store, tenant_id, assignment, repo_root) → ExecutionEnvironment` |
| Local | `kind="local"`；**不**分配 sandbox、不创建容器 |
| 接线 | **未被** `allocate_sandbox_for_execution` / `execution_runner` / `assignment_scheduler` 调用 |

B3 接入原则：调度（B4）继续只选人/入队；**环境解析与容器生命周期**落在 Provider + `sandbox_manager` / runner，禁止在 scheduler 内写死 Docker API。

建议扩展（设计，未编码）：

```text
ExecutionEnvironmentProvider
  resolve(...)           # 决定 kind + 资源配额提示
  provision(execution)   # workspace +（docker）create/start；返回 sandbox 行
  attach_runner(...)     # 供 Worker 取得可执行 Environment
  teardown(sandbox, reason)  # stop/kill/rm + workspace 策略
```

V1 Local 保持现行为；Docker Provider 实现同一协议。配置选择：`platform.sandbox.mode ∈ {require_docker, allow_local, local_only}`（与 P1 Batch 3 一致）。

---

## 3. Docker Provider 接入方式（目标形态）

```text
Assignment (B4) ──► execute_agent_instance / dispatch
                      │
                      ├─ B1 Gate（不变）
                      ├─ create AgentExecution
                      └─ provider.provision(execution)
                            ├─ workspace（复用 prepare_execution_workspace）
                            ├─ docker create + start（每 Execution 唯一 name/id）
                            └─ sandbox_instances.mode=docker, container_id 持久化
                      │
                      └─ enqueue payload（sandbox_mode=docker, container_id, …）

Worker claim
  ├─ B1 claim Gate（不变）
  ├─ B4 QUEUED→RUNNING（不变）
  └─ run_docker_sandbox_job（新分支，替代强制 local）
        ├─ docker exec / SafeDockerEnvironment 绑已 start 的容器
        ├─ 证据：hostname/pid/cgroup 或 `/etc/hostname` 写入 artifacts
        └─ 终态 → B4 complete_assignment_from_execution
              └─ provider.teardown / release_sandbox（可配置保留证据）
```

**禁止**：Docker 不可用时静默改 local（除非 `allow_local` + 审计）。  
**禁止**：Agent 命令请求 `--privileged`、挂载 docker.sock、自行 `docker run`（命令策略已部分拦截，B3 须保持并强化）。

---

## 4. 生命周期映射

| 平台实体 | Docker / FS 对应 | 备注 |
| --- | --- | --- |
| `OrchestrationAssignment` | 不直接绑容器 | 经 Execution；B4 状态机不变 |
| `AgentInstance` | 无常驻容器 | 并发额度仍是 DB `running_assignment_count` |
| `AgentExecution` | **1:1** 容器 + workspace | `aex_*` → `ifb-sbx_*` / workspace 目录 |
| `SandboxInstance` | 容器元数据行 | `mode`、`workspace_path`、`image`、`hardening.container_id` |
| Queue Job | 执行载体 | claim 后再 start agent；cancel → dead + kill 容器 |
| Lease | 超时回收钩子 | 已有 `reclaim_timed_out`；B3 须保证 kill 容器而非只删行 |

异常映射（设计）：

| 事件 | Execution | Assignment（B4） | 容器 |
| --- | --- | --- | --- |
| docker unavailable（require） | FAILED / BLOCKED `docker_unavailable` | FAILED 或 RETRY_PENDING | 无 |
| 容器 OOM / 非 0 退出 | FAILED | 同 B4 complete 规则 | rm |
| timeout / lease 过期 | TIMED_OUT | FAILED/RETRY | kill + rm |
| cancel | CANCELLED | CANCELLED + 释放额度 | kill + rm |
| 成功 | SUCCEEDED | SUCCEEDED + tick | 可配置保留或清理 |

---

## 5. 文件系统、Workspace、隔离

**已有：**

- 每 Execution：`.issue-fix-bot/sandboxes/{execution_id}/workspace`（worktree / local clone / init）。  
- Docker 绑定：`build_docker_run_args` → `-v {repo}:/workspace`，workdir `/workspace`。  
- 权限画像写入 workspace；命令 blocklist（sudo/docker.sock/元数据服务等）。

**B3 要求：**

- 仅挂载该 Execution 的 workspace（及只读工具如 `uv`）；**不**挂载宿主机整仓其它租户路径、secrets 目录、docker.sock。  
- 只读根文件系统 + tmpfs（配置已有 `sandbox_read_only_root`）。  
- Artifact 收集：优先在挂载卷内写出，再由宿主机 Worker 索引（与现 `artifact_dir` 模式兼容）。  
- **不**宣称：容器 = 绝对安全隔离（共享内核；Docker Desktop 后端另有限制）。

---

## 6. 资源限制

`BotConfig` / `build_docker_run_args` 已具备：

| 资源 | 配置 | 默认 |
| --- | --- | --- |
| 内存 | `sandbox_memory_mb` | 2048 |
| CPU | `sandbox_cpus` | 2.0 |
| PIDs | `sandbox_pids_limit` | 256 |
| 单命令超时 | `timeout`（env） / `timeout_seconds` | 命令级 ≤120s；任务级 1800s |
| 网络 | `sandbox_network` | `none`（默认拒绝出站） |

B3：这些限制必须在 **实际 start 的容器** 上生效（今日 create 的 run_args 未完整贯穿到平台 runner）。任务级超时需与 lease / `execution_control.reclaim_timed_out` 对齐并 **kill 容器**。

---

## 7. 安全边界

| 边界 | 现状 / B3 要求 |
| --- | --- |
| 网络 | 默认 `none`；非 none 时可选转发代理；禁止默认开放任意出站 |
| Docker Socket | 命令策略禁止；**禁止**挂载 `/var/run/docker.sock` |
| 权限提升 | `--cap-drop ALL`、`no-new-privileges`；禁止 Agent 自提权 |
| 用户 | `sandbox_user`（host/none/显式）；Windows Desktop 用 `65534:65534` 等 |
| Privileged | **永不**由 Agent 或默认 Provider 开启 |
| B1 Gate | 入队前 + claim 再鉴权；容器内执行 **不等于** 授权 |
| 秘密 | `sanitized_env` / 禁止 secret env 进入模板；容器 env 最小化 |

Docker Desktop（Windows）≠ 生产 Linux 隔离证据；真实隔离验收以 Linux+Docker CI 为准。

---

## 8. 异常退出、超时、取消、清理

**现状缺口：**

- `docker create` + `sleep infinity` 后 **无 start**，Agent 不在容器内。  
- `release_sandbox` 会 `docker rm -f`，但成功路径常不 release。  
- `cancel_execution` 释 sandbox / 标 CANCELLED，但对「正在跑的 Local 进程」杀伤力有限；容器路径需 `docker kill`。  
- 与 P0 Validation「状态已取消但线程仍写」同构风险——B3 应用 **可杀执行单元（容器）** 收敛。

**B3 清理策略（建议）：**

1. 失败 / 取消 / 超时：立即 `kill` → `rm`；workspace **保留**证据一段时间（可配置 TTL）。  
2. 成功：默认 `rm` 容器；workspace/artifacts 按租户策略保留或归档后删。  
3. Reclaim：lease 过期必须杀容器，并把 Execution→TIMED_OUT，再走 B4 complete（若尚 assignment 则仅 execution）。

---

## 9. 与 B1 / B4 的兼容性

| 系统 | 兼容约束 |
| --- | --- |
| B1 | 不削弱 Gate；Docker provision **在 Gate 之后**；claim 后再鉴权仍在 `process_one_job` |
| B4 | 不改状态机字面量与 complete 幂等；Sandbox/容器失败映射为 Execution 终态 → `complete_assignment_from_execution` |
| B2 | Apply/Delivery 仍认 Artifact；容器只影响 **如何产生** patch，不自动 Apply |
| Provider | 调度不得 import docker SDK；只依赖 Provider 抽象 |

`ExecutionEnvironmentProvider` 今日未接线——B3 实现时是 **接线 + Docker 实现**，不是重写 B4。

---

## 10. Windows 10 + Docker Desktop

| 事实 | 含义 |
| --- | --- |
| `resolve_platform_sandbox_mode`：`os.name == "nt"` → **local** | 平台路径在 Windows 上从不选 docker |
| `resolve_sandbox_mode(auto)`：Windows → local | CLI auto 同样降级 |
| Docker Desktop 可跑 Linux 容器 | 开发可行，但路径、卷、UID 与 Linux 有差异 |
| 根 Dockerfile | 面向 **平台服务** 镜像，不是 Agent sandbox 镜像（`sandbox_image` 默认 `issue-fix-bot-sandbox:ci`） |

开发方案：

1. **实现与单测**：Windows 可跑「模式解析 / 禁止静默降级 / Provider 契约」UT（无 Docker）。  
2. **真实 Docker IT/E2E**：Linux CI 或显式 `DOCKER_HOST` + Desktop；标记 `requires_docker`。  
3. Windows 上 `require_docker`：应 **失败**（`docker_unavailable` / `platform_unsupported`），不得假 PASSED。  
4. 文档化：开发者本机 Desktop 冒烟步骤；CI 为签收证据源。

---

## 11. 与任务书 DoD 的差距摘要

| DoD | 现状 |
| --- | --- |
| 命令在容器内有证据 | **无**（强制 local） |
| 不可用 → 失败非静默 local | **否**（Windows/无 Docker → local） |
| cancel 后容器 killed | create-only；无运行中容器可杀证明 |
| 每 Execution 独立 container | create 有 name；未贯穿 runner |
| Linux CI 绿 / Windows BLOCKED | 待 B3 测试计划 |

---

## 12. 下一步

1. 审查本文件 + `B3_IMPLEMENTATION_PLAN.md` / `B3_TEST_PLAN.md` / `B3_KNOWN_LIMITATIONS.md`。  
2. **确认前禁止功能编码。**  
3. 确认后按实现计划分 PR：Provider 接线 → start/exec → 禁静默降级 → cancel/kill → CI。
