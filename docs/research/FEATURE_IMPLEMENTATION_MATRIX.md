# Issue Fix Bot — 功能实现状态矩阵

> 状态仅依据源码与测试文件确认。  
> **已实现** = 有可执行逻辑 + 通常有测试；**部分实现** = 主路径可用但缺深度/真实隔离/闭环；**未实现** = 代码中无实质逻辑；**无法确认** = 证据不足。

## 总览表

| 功能模块 | 实现状态 | 完成程度 | 主要代码位置 | 存在的问题 / 边界 |
| --- | --- | --- | --- | --- |
| GitHub 仓库接入（App/OAuth/绑仓） | 已实现 | 高 | `platform/oauth.py`, `http_api` github/*, `bindings.py`, `github_app.py` | 依赖公网与正确回调 URL |
| Issue 事件处理（@bot 评论） | 已实现 | 高 | `webhook.py`, `github_events.py`, `prepare.py`, workflows | Webhook 仅处理 `issue_comment`（+ping） |
| PR 代码审查（review 模式） | 已实现 | 中 | `agent_runner` review prompts, `prepare`, reply/publish 路径 | 审查以评论/分析为主，非完整 PR bot 产品 |
| CI 失败自动修复 | 已实现 | 中高 | `prepare_ci.py`, `ci-fix.yml`, `github_events` CI | 依赖 GHA 权限与失败事件接线 |
| Agent 调用与任务执行 | 已实现 | 高 | `agent_runner.py`, `queue.py`, `runtime_adapter.py` | 执行层单 Agent；平台编排是分配层 |
| 模型配置 / 路由 / 故障切换 | 已实现 | 高 | `provider_config.py`, `model_routing.py`, `agent_runner` failover | LiteLLM 依赖外网拉价目表时可降级 |
| 任务队列 / 并发 / 重试 | 已实现 | 高 | `queue.py`, `redis_queue.py`, lease/reclaim | 去重主要靠 delivery_id/业务逻辑，非全局幂等总线 |
| Docker 沙箱与权限隔离 | 部分实现 | 中 | `sandbox.py`, `sandbox_policy.py` | 默认可走 local；Compose 不挂 docker.sock；隔离在 docker 模式才强 |
| Patch 生成/应用/集成 | 已实现 | 高 | `patch.py`, `integration_manager.py`, `artifact_validate.py` | 平台 collect 可无真实 patch artifact（path_plan） |
| 测试执行 | 已实现 | 高 | `agent_runner._run_tests`, `quality_manager.py` | 依赖仓库 `test_command` 配置正确 |
| Draft PR 创建 | 已实现 | 高 | `publisher.py`, `delivery_publisher.py` | 明确 draft、需人工合并 |
| Web 控制台 | 已实现 | 高 | `frontend/`, `console.py`, `http_api.py` | 部分页依赖登录后租户数据 |
| 多仓库管理 | 已实现 | 高 | `fleet.py`, `repositories` 表, Repositories 页 | Fleet + 平台 allowlist 两套策略需理解叠加 |
| 成本统计与限制 | 已实现 | 高 | `cost.py`, `cost_manager.py`, `usage_records` | Fleet 成本查询有熔断；ledger/预算需任务真正跑过 |
| 安全策略与审计 | 已实现 | 中高 | `audit.py`, path/command 策略, secrets, webhook HMAC | Skill 安全为启发式扫描；审计非全量字段级 |
| 需求中心 | 已实现 | 高 | `requirements` API + SPA | GitHub Issue 自动同步为需求：部分/视接线 |
| 项目上下文扫描 | 已实现 | 中 | `context_scan.py`, contexts API | 扫描深度与语言覆盖有限 |
| AI 开发计划 + 风险策略 | 已实现 | 中高 | plans API, `policy.py` | 任务拆解多为结构化输入，非强 LLM 自动规划 |
| 决策/审批中心 | 已实现 | 中 | `decisions` 表/API, Decisions 页 | 与 workflow approval 节点并存，自动化闭环有限 |
| Agent Registry | 已实现 | 高 | `agent_registry.py`, Agents 页 | 内置角色模板 |
| Orchestrator | 部分实现 | 中 | `orchestrator.py` + assignments | **Team planning**，非自主多 Agent 对话编排 |
| Workflow Engine | 已实现 | 中 | `workflow_manager.py` | 状态机可用；与真实 agent 步进深度耦合中等 |
| Skills | 已实现 | 中 | `skill_manager.py` | Markdown skill + grant；运行时注入深度需结合 execute 路径 |
| 监控/心跳/恢复 | 已实现 | 高 | `ops/*`, `recovery.py`, Monitoring 页 | local 无 worker 时显示心跳过期属预期 |
| 备份恢复 / 发布打包 | 已实现 | 高 | `migrate.py`, `deploy/*.sh`, `pack_release.py` | — |
| 多租户商业计费 | 未实现 | — | — | 仅有 usage/budget，无计费产品 |
| 强制每执行独立 Docker 容器 | 部分实现 | 低-中 | sandbox docker + sandbox_instances | 默认常 local；非强制 |

---

## 分项明细（名称 / 实现 / 入口 / 测试 / 完整度）

### GitHub 仓库接入

- **实现：** OAuth 登录、App installation callback、available-repos、bind repository、installation token 解析。
- **代码：** `platform/oauth.py`；`http_api` `/api/auth/*`、`/api/github/*`、`/api/repositories*`；`github_app.py`；`bindings.py`。
- **入口：** SPA Login/Onboarding/Repositories；CLI `repos`。
- **测试：** `tests/test_platform.py`、`test_github_app.py`、`test_platform_dispatch.py` 等。
- **完整度：** 高（需真实 GitHub 配置）。

### Issue 事件处理

- **实现：** HMAC 验签；仅 `issue_comment` 解析 `@bot fix|explain|review`；可 dispatch。
- **代码：** `webhook.py`：`verify_signature`、`decide_webhook_action`；`github_events.detect_bot_mode`。
- **入口：** `issue-fix-bot webhook handle|serve`；GHA workflow。
- **测试：** `tests/test_webhook.py`、`test_github_events.py`。
- **完整度：** 高（事件类型范围窄是产品设计而非缺陷）。

### PR 处理与代码审查

- **实现：** `review` 模式 prompt + agent；可 reply；publisher 用于 fix 出 PR。
- **代码：** `prompts.REVIEW_SYSTEM_TEMPLATE`；`agent_runner` readonly_mode；`cli reply/publish`。
- **测试：** `test_agent_runner.py`（explain/review 脏树）、`test_publisher.py`。
- **完整度：** 中（审查闭环弱于 fix）。

### CI 失败自动修复

- **实现：** `prepare_ci` 构建 `ci_fix` 上下文；专用 workflow。
- **代码：** `prepare_ci.py`；`.github/workflows/ci-fix.yml`。
- **测试：** `test_prepare_ci.py`、`test_github_events_ci.py`。
- **完整度：** 中高。

### Agent 调用与执行

- **实现：** mini-swe-agent；队列 worker 执行；平台 Runtime Adapter 入队。
- **代码：** `agent_runner.run_agent`；`queue.run_worker`；`runtime_adapter.execute_agent_instance`。
- **测试：** `test_agent_runner.py`、`test_platform_runtime_adapter.py`、`test_platform_exe022_execution.py`。
- **完整度：** 高；**单 Agent 执行**。

### 模型配置 / 路由 / 切换

- **实现：** 租户 `provider_configs`；env 回退；`fallback_models` + retryable error 切换。
- **代码：** `provider_config.py`；`model_routing.py`；`agent_runner` failover 循环。
- **测试：** `test_model_routing.py`、`test_platform_provider_config.py`、`test_agent_runner.py::failover`。
- **完整度：** 高。

### 队列 / 并发 / 重试 / 去重

- **实现：** max_inflight、attempts、backoff、lease reclaim；Redis 可选。
- **代码：** `queue.py`、`redis_queue.py`。
- **测试：** `test_queue.py`、`test_queue_lease.py`、`test_redis_queue.py`。
- **完整度：** 高；跨通道精确去重为部分。

### Docker 沙箱

- **实现：** docker 参数：`network` 默认策略、`cap-drop ALL`、`no-new-privileges`、内存/CPU/pids、只读根、非 root user、命令黑名单/权限 env。
- **代码：** `sandbox.py`：`build_docker_run_args`、`sandbox_hardening_report`；`sandbox_policy.py`。
- **测试：** `test_sandbox.py`、`test_platform_exe021_sandbox.py`、`test_platform_exe023_025.py`。
- **完整度：** 中——**local 模式无容器隔离**；生产 Compose 文档明确不挂 socket。

### Patch / 集成

- **实现：** generate/apply/inspect；平台 collect/apply；EXE-026 校验。
- **代码：** `patch.py`；`integration_manager.py`；`artifact_validate.py`。
- **测试：** `test_patch.py`、`test_platform_integration_apply_delivery.py`、`test_artifact_validate_exe026.py`。
- **完整度：** 高；无 artifact 时 path_plan 是降级路径。

### Draft PR

- **实现：** `create_pull_request` draft；delivery dry_run 合成 URL。
- **代码：** `publisher.publish_changes`；`delivery_publisher.publish_delivery`。
- **测试：** `test_publisher.py`；integration publish dry_run 测试。
- **完整度：** 高。

### Web 控制台

- **实现：** 全套 SPA 页面 + `/api/status` + 平台 API。
- **代码：** `frontend/src/pages/*`；`console.py`。
- **测试：** `test_console.py`、`test_console_integration.py`（偏后端）。
- **完整度：** 高（E2E UI 自动化有限）。

### 成本与审计

- **实现：** 单次/日限额；平台日预算 `enforce_budget`；`audit_logs`；`usage_records`。
- **代码：** `cost.py`；`cost_manager.py`；`audit.py`。
- **测试：** `test_cost.py`、`test_platform_cost_budget.py`、`test_platform_audit.py`、`test_fleet_cost_circuit.py`。
- **完整度：** 高。

### Orchestrator / Workflow / Skills

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| Team Plan 分配 | 已实现 | `orchestrator.build_team_plan` |
| 自主多 Agent 对话协作 | 未实现 | 无共享会话/协商协议代码 |
| Workflow 状态机 | 已实现 | `workflow_manager.py` + 测试 |
| Skills CRUD/安全扫描 | 已实现 | `skill_manager.py` + 测试 |

---

## 测试覆盖索引（文件级）

见 `tests/test_*.py`：平台域覆盖面广（agents/plans/workflows/skills/sandbox/execution/delivery/migrate/accept_*）。  
执行命令（文档性，本次调研未跑）：`uv run pytest`（`pyproject.toml` `[tool.pytest.ini_options]`）。
