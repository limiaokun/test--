# Issue Fix Bot — 完整项目技术调研报告

> **调研日期：** 2026-12-05  
> **代码版本：** `0.1.0`（`pyproject.toml` / `issue_fix_bot.__version__`）  
> **方法：** 只读源码、配置、测试与部署脚本；**未修改业务代码**；**未执行会产生副作用的测试/脚本**。  
> **原则：** 只把代码中可确认的能力标为已实现；文档/路线图单独标注。  
> **配套文档：**  
> - [PROJECT_STRUCTURE.md](./PROJECT_STRUCTURE.md)  
> - [FEATURE_IMPLEMENTATION_MATRIX.md](./FEATURE_IMPLEMENTATION_MATRIX.md)  
> - [ARCHITECTURE_DIAGRAMS.md](./ARCHITECTURE_DIAGRAMS.md)  
> - [GAP_ANALYSIS.md](./GAP_ANALYSIS.md)

---

## 1. 项目基本信息

### 1.1 定位与当前实际用途

**产品定位（与 README / `pyproject.toml` description 一致）：** 自托管的 maintainer 触发型 GitHub Issue → Draft PR 助手。

**当前实际用途（以代码为准）：**

1. **路径 A — GitHub Actions / CLI 流水线**  
   `prepare` → `agent` → `publish`/`reply`：在目标仓或 runner 上跑单 Agent，产出 Draft PR 或 Issue 评论。
2. **路径 B — 自托管平台控制台**  
   OAuth 登录、GitHub App 绑仓、需求/计划/决策/Agent Registry/编排/工作流/Skills/集成交付/成本审计；执行仍通过队列复用同一 Agent 流水线（`runtime_adapter`）。

**明确不做（代码与 README 一致）：** 不自动合并 PR；不托管用户 GitHub/模型密钥于 SaaS；不代付模型费用。

### 1.2 主要技术栈及版本

| 层 | 技术 | 版本依据 |
| --- | --- | --- |
| 语言 / 包 | Python | `requires-python >=3.11`；项目 `0.1.0` |
| Agent | `mini-swe-agent` | `>=2.0,<3`；`DefaultAgent` + `LitellmModel` |
| GitHub | `PyGithub` | `>=2.6,<3` |
| 配置/模型 | pydantic、PyYAML、python-dotenv、cryptography | 见 `pyproject.toml` |
| 队列（可选） | redis | optional `>=5,<6` |
| 前端 | React 19、react-router-dom 7、Vite 8、Tailwind 4、TypeScript | `frontend/package.json` |
| 前端 lint | oxlint | `npm run lint` |
| 后端质量 | pytest、ruff | `[dependency-groups] dev` |
| 数据库 | SQLite | `platform/db.py` → `.issue-fix-bot/platform.sqlite3` |
| 部署 | Docker Compose、systemd | `deploy/`、根目录 `docker-compose.yml` |

**说明：** LiteLLM 经 `mini-swe-agent` 的 `LitellmModel` 间接使用，不在 `pyproject.toml` 顶层直接声明。

### 1.3 启动与部署方式

| 方式 | 入口 |
| --- | --- |
| 本地 CLI | `uv run issue-fix-bot <subcommand>`（`cli:main`） |
| 控制台 | `issue-fix-bot console serve`（`console.py` + `platform.http_api`） |
| Compose | `deploy/compose-up.sh` + `docker-compose.yml`（console + worker + redis） |
| systemd | `deploy/issue-fix-bot.service`、`issue-fix-bot-worker.service` |
| 仅 Actions | 目标仓拷贝 `.github/workflows/issue-fix.yml`、`ci-fix.yml` |
| 健康检查 | `/health`、`/ready`（平台） |
| 验收脚本 | `scripts/accept_install.py`、`accept_release.py`（调研未执行） |
| 发布打包 | `scripts/pack_release.py` → `dist/` |

### 1.4 当前开发阶段

- **版本标签：** 仓库已有 **v0.1.0** 发布与验收文档（`deploy/ACCEPTANCE.md` REL-040～045）。
- **阶段判断：** **V1 可自托管验收完成** 的产品原型/MVP+；平台域模型已超出「纯 Issue Bot」，覆盖需求→计划→编排→交付骨架。
- **无进行中半成品功能开关：** 调研未见 feature flag 表明「正在实现」的大块未完成功能；差距项多为产品深化而非半截代码。

### 1.5 目录结构概要

详见 [PROJECT_STRUCTURE.md](./PROJECT_STRUCTURE.md)。核心：

- `issue_fix_bot/` — CLI 流水线 + `platform/` 自托管平台  
- `frontend/` — 运维 SPA  
- `tests/` — pytest（约 63 个测试文件）  
- `deploy/`、`docs/`、`examples/`、`scripts/`、`.github/`

---

## 2. 当前系统架构

### 2.1 整体架构

见 [ARCHITECTURE_DIAGRAMS.md §1](./ARCHITECTURE_DIAGRAMS.md)。摘要：

```text
GitHub (Issues/App/Webhook/Actions)
        │
        ├─► prepare / prepare-ci ──► agent_runner (mini-swe) ──► publisher/reply
        │         ▲                         │
        │         │                    sandbox local|docker
        │         │                         │
控制台 SPA ──► http_api/store/SQLite ──► runtime_adapter ──► JobQueue ──► worker
                                                    │
                                               Redis 可选
```

### 2.2 前端 / 后端 / 数据库 / 队列 / Agent 关系

| 组件 | 角色 |
| --- | --- |
| `frontend` SPA | 调 `/api/*`（session cookie）管理租户资源与任务 |
| `console` + `http_api` | 静态资源 + 平台 REST + 状态 API |
| SQLite | 平台权威状态 |
| 文件队列 / Redis | Job 持久化与 worker 消费 |
| `agent_runner` | **唯一** Agent 执行实现：单 `DefaultAgent` |
| Docker/local sandbox | Agent 命令执行环境 |

### 2.3 核心模块职责

见 [PROJECT_STRUCTURE.md §2](./PROJECT_STRUCTURE.md)。平台侧关键模块：`store`、`orchestrator`（Team Plan）、`runtime_adapter`、`integration_manager`、`delivery_publisher`、`quality_manager`、`workflow_manager`、`skill_manager`、`cost_manager`、`audit`。

### 2.4 模块调用关系（简化）

```text
webhook/GHA → prepare* → RunContext
runtime_adapter / queue worker → agent_runner.run_agent → patch + tests
publisher / delivery_publisher → GitHub Draft PR
http_api → store → SQLite
orchestrator.build_team_plan → assignments →（可选）execute instances → queue
```

### 2.5 核心业务数据流

平台路径：Requirement → Development Plan（+ policy）→ Orchestration Team Plan → Agent Execution(s) → Integration collect/apply → Quality → Delivery Draft PR。  
Actions 路径：Issue 评论 → prepare → agent → publish。  
细节图见 [ARCHITECTURE_DIAGRAMS.md](./ARCHITECTURE_DIAGRAMS.md)。

---

## 3. 已实现功能清单

完整矩阵见 [FEATURE_IMPLEMENTATION_MATRIX.md](./FEATURE_IMPLEMENTATION_MATRIX.md)。本节只列**代码可确认已实现/部分实现**项。

| 模块 | 状态 | 关键实现 | 入口 | 测试 | 完整度 |
| --- | --- | --- | --- | --- | --- |
| GitHub 仓接入 | 已实现 | oauth、github_app、bindings | SPA / `/api/github/*` | test_platform / test_github_app | 高 |
| Issue 事件 | 已实现 | webhook HMAC + issue_comment | webhook handle/serve；GHA | test_webhook | 高 |
| PR review | 已实现 | mode=review 只读 agent | prepare + reply | test_agent_runner | 中 |
| CI 失败修复 | 已实现 | prepare_ci + ci-fix.yml | GHA | test_prepare_ci | 中高 |
| Agent 执行 | 已实现 | mini-swe DefaultAgent | `cli agent` / worker | test_agent_runner | 高 |
| 模型路由/failover | 已实现 | model_routing + candidates 循环 | agent_runner | test_model_routing | 高 |
| 队列/并发/重试 | 已实现 | queue / redis_queue lease | `queue worker` | test_queue* | 高 |
| Docker 沙箱 | **部分** | build_docker_run_args hardening | sandbox 配置 | test_sandbox* | 中（默认可 local） |
| Patch/集成 | 已实现 | patch + integration_manager | publish / API integrations | test_patch / integration | 高 |
| 测试执行 | 已实现 | `_run_tests` + quality_manager | agent / quality | 多项 | 高 |
| Draft PR | 已实现 | publisher / delivery_publisher | publish API | test_publisher | 高 |
| Web 控制台 | 已实现 | frontend pages + console | console serve | test_console* | 高 |
| 多仓 | 已实现 | fleet + repositories | Fleet/Repos 页 | 平台测试 | 高 |
| 成本限制 | 已实现 | cost + cost_manager.enforce_budget | dispatch / agent | test_cost* | 高 |
| 审计 | 已实现 | audit_logs | API / Audit 页 | test_platform_audit | 中高 |
| 需求/上下文/计划/决策 | 已实现 | 对应表 + API | SPA | test_platform* | 中～高 |
| Agent Registry | 已实现 | agent_registry | Agents API/页 | 有 | 高 |
| Orchestrator | **部分** | `build_team_plan` 分配，非多 Agent 对话 | Orchestrations API | 有 | 中 |
| Workflow | 已实现 | workflow_manager | Workflows API | 有 | 中 |
| Skills | 已实现 | skill_manager CRUD/扫描/grant | Skills API | 有 | 中 |

**未实现（代码无实质逻辑）：** 商业计费 SaaS；真·多 Agent 协商运行时；强制每任务独立强隔离集群。

---

## 4. 核心业务流程

流程图见 [ARCHITECTURE_DIAGRAMS.md](./ARCHITECTURE_DIAGRAMS.md)。入口与关键函数如下。

### 4.1 GitHub Issue 触发自动修复

1. GHA `issue-fix.yml` 或 `webhook.decide_webhook_action`（`issue_comment` + `@bot fix`）。  
2. `prepare.py` 校验权限/配置 → 写出 `RunContext`。  
3. `agent_runner.run_agent` → patch + tests。  
4. `publisher.publish_changes` → Draft PR。  

**入口：** `cli prepare` / `cli agent` / `cli publish`；`github_events.detect_bot_mode`。

### 4.2 Agent 接收任务、分析、生成修改

1. `run_agent(context, repo_dir, output_dir)`。  
2. `create_environment` → local 或 docker。  
3. `LitellmModel` + `DefaultAgent(...).run(build_task(context))`。  
4. 模型 failover：`is_retryable_model_error` → 下一 candidate。  
5. 非 readonly：生成 `changes.patch`、跑 `_run_tests`。  

**关键函数：** `agent_runner.run_agent`、`sandbox.create_environment`、`prompts` 模板。

### 4.3 Patch 检查、应用、测试、PR

1. `patch` 模块 generate/inspect/apply + 路径策略。  
2. `artifact_validate`（EXE-026）。  
3. Agent 内 `_run_tests`；平台侧 `quality_manager`。  
4. `publisher` / `delivery_publisher.publish_delivery`（可 dry_run）。  

### 4.4 CI 失败自动修复

1. `.github/workflows/ci-fix.yml`。  
2. `prepare_ci.py` → mode=`ci_fix` 的 `RunContext`。  
3. 同 Agent → publish 路径。  

**测试：** `tests/test_prepare_ci.py`、`test_github_events_ci.py`。

### 4.5 Web 控制台查看与管理任务

1. SPA（Tasks / Monitoring / Integrations 等）→ `platformApi.ts`。  
2. `http_api`：`/api/tasks*`、cancel/retry/recover。  
3. 执行：`POST /api/agents/instances/{id}/execute` → `runtime_adapter` → 队列。  

**入口：** `issue-fix-bot console serve`。

---

## 5. Agent 系统专项分析（重点）

### 5.1 框架与执行方式

- **框架：** [mini-swe-agent](https://pypi.org) `DefaultAgent` + `LitellmModel`（见 `agent_runner.run_agent` 约 L194–213）。  
- **执行方式：** 同步 `agent.run(build_task(context))`；可选队列 worker 异步消费 Job。  
- **结论：执行层是单 Agent 架构。** 不要把 `platform.orchestrator` 说成多 Agent 协作运行时。

### 5.2 创建、初始化与调用

```text
RunContext + BotConfig
  → create_environment(config, repo_dir)
  → for model in model_candidates:
        LitellmModel(...)
        DefaultAgent(model, environment, system_template=..., step_limit, cost_limit, ...)
        agent.run(task)
```

平台路径：`runtime_adapter.execute_agent_instance` 组装 Job → `queue` → 同一 `run_agent`。

### 5.3 Agent 可用工具

- mini-swe-agent 环境暴露的 **shell/命令执行工具**（本地进程或 docker 内）。  
- **不是**开放式 MCP/Tool Registry；Skills 是 Markdown 能力说明 + grant，需结合注入路径理解，非任意插件热加载框架。

### 5.4 如何读改代码

- 在 `repo_dir` 工作区通过环境命令读写文件。  
- 结束后收集 diff → `changes.patch`；只读模式（explain/review）不提交改动。  
- 工作区脏文件过滤：忽略 `.issue-fix-bot/**`（`_agent_workdir_dirty`）。

### 5.5 任务拆分 / 子任务 / 多 Agent

| 能力 | 是否存在 |
| --- | --- |
| 单 Agent 多步（step_limit） | 是（DefaultAgent） |
| 平台 plan_tasks 结构化拆解 | 是（表 + API） |
| Orchestrator 角色/并行组分配 | 是（`build_team_plan`） |
| 运行时多 Agent 共享会话/协商 | **否** |
| 子 Agent 自动 spawn 协作协议 | **否** |

### 5.6 Orchestrator 含义（重要）

`issue_fix_bot/platform/orchestrator.py`：

- `normalize_role` / `assign_parallel_groups` / **`build_team_plan`**  
- 作用：**根据 plan_tasks 生成团队分配与并行组**（规划层）。  
- **不是**对话式 Multi-Agent Orchestrator。

### 5.7 模板、Skills、Workflows

- **Agent 模板/版本/实例：** `agent_registry.py` + DB 表 — **已实现**。  
- **Skills：** `skill_manager` 解析/安全扫描/publish/grant — **已实现（中等深度）**。  
- **Workflows：** `workflow_manager` 定义/版本/run/step 推进 — **已实现**；与 Agent 步进耦合中等。

### 5.8 失败处理

- 模型级：retryable → failover 下一模型并 `_reset_repo_for_retry`。  
- 队列级：attempts、backoff、lease reclaim。  
- 平台：execution cancel/timeout（`execution_control`）；task recover/stale。  
- Agent 未 Submitted：错误写入结果，不盲目 publish（由上层门禁）。

### 5.9 上下文构建与传递

- `RunContext`（`models.py`）：仓库、Issue/PR、mode、model candidates、config、权限等。  
- `prepare` / `prepare_ci` / 平台 adapter 写入。  
- Prompt：`prompts.py` 按 mode 选 system template + `INSTANCE_TEMPLATE`。

### 5.10 能力边界与不足

**具备：** 真实编码 Agent、测试、patch、Draft PR、模型 failover、成本上限、路径/命令策略、平台任务观测。  
**不足：** 无多 Agent 运行时；Skills≠通用 Tool 生态；沙箱默认可不隔离；Orchestrator 名实易混淆；平台 path_plan 可无真实 diff 仍走演示式交付。

---

## 6. 数据库和数据模型

### 6.1 数据库

- **引擎：** SQLite（标准库 `sqlite3`）。  
- **路径：** `.issue-fix-bot/platform.sqlite3`（运行时，gitignore）。  
- **版本：** 随 Python/SQLite 捆绑；无独立 Postgres。  
- **迁移：** `platform/migrate.py` 账本 + `db.py` 内增量 `CREATE`/`ALTER` 逻辑；`issue-fix-bot db status|migrate|restore`。

### 6.2 主要表（权威：`platform/db.py` SCHEMA）

身份与接入：`users`, `tenants`, `memberships`, `sessions`, `oauth_states`, `github_installations`, `projects`, `repositories`  

需求与计划：`requirements`, `project_contexts`, `context_versions`, `development_plans`, `plan_tasks`, `decisions`  

Agent 与编排：`agent_templates`, `agent_template_versions`, `agent_instances`, `orchestration_runs`, `orchestration_assignments`, `orchestration_events`, `agent_executions`, `sandbox_instances`  

集成交付：`integration_runs`, `integration_patches`, `delivery_records`, `quality_runs`  

工作流与 Skills：`workflow_definitions`, `workflow_versions`, `workflow_runs`, `workflow_steps`, `skills`, `skill_versions`, `skill_grants`  

运维：`tasks`, `task_attempts`, `task_artifacts`, `provider_configs`, `audit_logs`, `usage_records`

ER 图见 [ARCHITECTURE_DIAGRAMS.md](./ARCHITECTURE_DIAGRAMS.md)。

### 6.3 核心实体业务含义

| 实体 | 含义 |
| --- | --- |
| requirement | 平台需求（可挂 repository / 外部 source） |
| development_plan + plan_tasks | 开发计划与任务拆解 |
| decision | 审批/决策记录 |
| agent_* | 模板→版本→实例→execution |
| orchestration_* | Team plan 运行与分配事件 |
| integration_* / delivery / quality | 补丁集成与 Draft 交付、质量门 |
| workflow_* | 工作流定义与步进 |
| tasks | 统一任务观测表 |

### 6.4 仅文件 / 内存中的数据

| 数据 | 位置 |
| --- | --- |
| 文件队列 Job | `.issue-fix-bot/queue/` |
| Agent 产物 / 日志 | `.issue-fix-bot/platform-artifacts/`、任务 output_dir |
| 租约/心跳 | `ops/*` 租约文件、sandbox lease |
| 成本 ledger（CLI 侧） | 文件系统账本（`cost.py` 相关路径） |
| Bot YAML 配置 | 目标仓 / examples 配置文件 |
| 密钥明文 | **不应入库**；Fernet 加密存 provider；部署用 env/`secrets/` |

---

## 7. API 和外部集成

### 7.1 平台主要路由（`http_api.py`）

鉴权：`GET /api/auth/login|callback|me|recovery`，`POST /api/auth/logout`，`GET /api/setup/status`  

GitHub：`/api/github/install-url`、`installation/callback`、`available-repos`；repositories CRUD  

业务 CRUD（均需 session）：projects、requirements、contexts(+scan/confirm)、plans、decisions(+resolve)、agents/templates|instances|executions(+execute/cancel)、orchestrations(+start/pause/…)、sandboxes(+release/reclaim)、integrations(+collect/apply/quality/deliver/…)、deliveries(+publish)、workflows(+start/advance/…)、skills(+publish/grant/…)、tasks(+retry/cancel/recover)、costs/usage、audit、overview/monitoring 类聚合  

控制台另有非平台 status/queue API（`console.py` / `api.ts`）。

### 7.2 GitHub API

- **PyGithub** + **GitHub App JWT / installation token**（`github_app.py`、`github_client.py`）。  
- 用途：评论、开 Draft PR、列仓、dispatch、读 Issue/PR/CI 信息。  
- **写入策略：** 以 Draft PR / 评论为主，不自动 merge（publisher 路径）。

### 7.3 模型 API

- 经 **LiteLLM**（`LitellmModel`）；租户 `provider_configs` 或环境变量。  
- `model_routing` 提供候选与 failover 判定。

### 7.4 Webhook

- `webhook.verify_signature`（HMAC）。  
- 处理 **`issue_comment`（+ping）**；`decide_webhook_action` → 可 dispatch。  
- **非**全量 GitHub 事件总线。

### 7.5 其他第三方

- Docker Engine（可选沙箱）。  
- Redis（可选队列）。  
- 无强制云厂商锁定。

---

## 8. 安全性和可靠性

| 措施 | 状态 | 证据要点 |
| --- | --- | --- |
| Token/密钥存储 | **已实现** | env；`secrets` Fernet；不把真实密钥提交仓库 |
| Webhook 验签 | **已实现** | HMAC |
| Session / OAuth | **已实现** | sessions 表 + cookie |
| Agent 路径/命令策略 | **已实现** | sandbox_policy、patch 路径限制、命令黑名单 |
| Docker 隔离 | **部分** | docker 模式有 cap-drop/network/只读根等；**local 无容器**；Compose 常不挂 sock |
| 文件访问范围 | **部分～已实现** | 策略限制；local 模式下仍是宿主机进程权限 |
| 网络访问控制 | **部分** | docker network 可配；local 继承主机网络 |
| 敏感信息脱敏 | **已实现** | `_save_sanitized_log`、process 脱敏 |
| GitHub 写入隔离 | **已实现（产品层）** | Draft-only；人工合并 |
| 重复事件 | **部分** | delivery_id / 业务去重；非全局幂等总线 |
| 任务失败恢复 | **已实现** | queue retry、recover-stale、lease reclaim |
| 并发安全 | **已实现（够用）** | SQLite + lease；非分布式强一致 |
| 成本限制生效 | **已实现** | agent cost_limit；dispatch/日限额；`cost_manager.enforce_budget` 硬停 |

**完全缺失（相对目标平台）：** 强制每 execution 独立强隔离集群；细粒度多租户计费；字段级全能审计。

---

## 9. 测试与代码质量

### 9.1 框架与目录

- **pytest**，`testpaths = ["tests"]`，`addopts = -q`。  
- 约 **63** 个 `tests/test_*.py`，覆盖 CLI、webhook、queue、sandbox、patch、publisher、平台各域、migrate、accept 脚本逻辑等。

### 9.2 执行命令（文档性，本次未跑）

```bash
uv run pytest
uv run ruff check .
cd frontend && npm run lint && npm run build
```

### 9.3 静态检查

- Python：**ruff**（E/F/I/UP/B/SIM）。  
- 前端：**oxlint** + `tsc -b`（build）。  
- **无 mypy 强制配置**（无法确认全面类型门禁）。

### 9.4 技术债务（代码观察）

- `platform/store.py`、`http_api.py` 体量大，路由手写正则分发。  
- CLI 路径与平台路径双轨，认知成本高（但有意复用执行层）。  
- Orchestrator 命名易误导。  
- path_plan 无真实 patch 的交付路径利于演示、不利生产门禁。  
- 重复：成本/审计在 CLI 与平台两套表意需对齐理解。

---

## 10. 当前项目能力总览

| 功能模块 | 实现状态 | 完成程度 | 主要代码位置 | 存在的问题 |
| --- | --- | --- | --- | --- |
| GitHub 仓库接入 | 已实现 | 高 | oauth, github_app, bindings | 依赖公网回调配置 |
| Issue 事件处理 | 已实现 | 高 | webhook, prepare, GHA | 事件类型仅 issue_comment 主路径 |
| PR 代码审查 | 已实现 | 中 | agent_runner review | 闭环弱于 fix |
| CI 失败自动修复 | 已实现 | 中高 | prepare_ci, ci-fix.yml | 依赖 Actions 接线 |
| Agent 执行 | 已实现 | 高 | agent_runner, queue | 单 Agent |
| 模型路由/failover | 已实现 | 高 | model_routing, provider_config | 依赖外网 Provider |
| 任务队列 | 已实现 | 高 | queue, redis_queue | 跨通道去重部分 |
| Docker 沙箱 | 部分实现 | 中 | sandbox, sandbox_policy | 默认可 local |
| Patch/集成 | 已实现 | 高 | patch, integration_manager | path_plan 可无真实 diff |
| 测试执行 | 已实现 | 高 | _run_tests, quality_manager | 依赖 test_command |
| Draft PR | 已实现 | 高 | publisher, delivery_publisher | — |
| Web 控制台 | 已实现 | 高 | frontend, console, http_api | UI E2E 有限 |
| 多仓库 | 已实现 | 高 | fleet, repositories | 与 allowlist 叠加需理解 |
| 成本限制 | 已实现 | 高 | cost, cost_manager | — |
| 审计 | 已实现 | 中高 | audit.py | 非字段级全能 |
| 需求中心 | 已实现 | 高 | requirements | Issue 双向同步未完整 |
| 项目上下文 | 已实现 | 中 | context_scan | 扫描深度有限 |
| AI 开发计划 | 已实现 | 中高 | plans, policy | 非强 LLM 自动规划器 |
| 决策中心 | 已实现 | 中 | decisions | 与强制闸门闭环有限 |
| Agent Registry | 已实现 | 高 | agent_registry | — |
| Orchestrator | 部分实现 | 中 | orchestrator.py | 仅 Team Plan |
| Workflow Engine | 已实现 | 中 | workflow_manager | 与执行耦合中等 |
| Skills/Tools | 部分实现 | 中 | skill_manager | 无通用 Tool Registry |
| 监控/恢复 | 已实现 | 高 | ops, recovery | — |
| 商业计费 | 未实现 | — | — | — |
| 强制独立容器/执行 | 部分实现 | 低-中 | sandbox_instances | 非强制 |

---

## 11. 与目标产品规划的差距

详见 [GAP_ANALYSIS.md](./GAP_ANALYSIS.md)。

**一句话：** 平台**域模型与控制面**已接近「AI Native 软件开发管理」骨架；**执行运行时仍是单 Agent + 可选 Team 分配**。自主多 Agent Orchestrator、强制独立 Docker 沙箱集群、统一需求双向同步、决策强制闸门等需演进而非推倒重写。

---

## 12. 后续开发建议

### 12.1 最值得保留

1. prepare → agent → publish **契约**与 Actions/平台双路径复用。  
2. SQLite 已齐的领域表。  
3. Draft-only、密钥自托管、成本硬停等安全产品边界。  
4. 验收/打包/Compose/systemd 运维资产。

### 12.2 优先解决问题

1. 澄清并文档化：**Orchestrator = Team Plan**，执行 = 单 Agent。  
2. 生产 **沙箱策略**（何时强制 docker）。  
3. **审批未通过不可 start** 的强制闸门。  
4. **真 patch 门禁**（区分演示 path_plan 与生产交付）。  
5. Issue ↔ Requirement 同步。  
6. 编排→集成→交付自动推进，减少手工步骤。

### 12.3 技术栈

**无需更换。** Python 3.11 + mini-swe + LiteLLM + React + SQLite 匹配 V1/V2 演进；大规模多租户再评估 Postgres。

### 12.4 重构范围

- **不建议整体重写。**  
- 可局部：拆分 `http_api`/`store`；统一 workflow 与 orchestration 主控；若做多 Agent，**新增协作运行时层**，勿破坏 CLI 契约。

### 12.5 推荐下一阶段顺序

```text
P0  语义澄清 + 生产沙箱策略
P1  审批闸门 + 真 patch 交付门禁
P2  Issue↔需求同步 + 自动推进集成/交付
P3  （可选）远程 Sandbox 服务、Tool Registry、Postgres
```

---

## 13. 关键代码证据

### 13.1 单 Agent + mini-swe + failover

**文件：** `issue_fix_bot/agent_runner.py`  
**函数：** `run_agent`  

证据：创建 `LitellmModel` + `DefaultAgent`，循环 `context.model_candidates`，`is_retryable_model_error` 时切换（约 L150–227）。

### 13.2 Orchestrator 为 Team Plan

**文件：** `issue_fix_bot/platform/orchestrator.py`  
**函数：** `build_team_plan`, `assign_parallel_groups`, `normalize_role`  

证据：根据 plan tasks 生成角色与并行组；无多 Agent 对话循环。

### 13.3 沙箱模式可降级 local

**文件：** `issue_fix_bot/sandbox.py`  
**函数：** 模式解析（约 L107–118）、`build_docker_run_args` / `sandbox_hardening_report`  

证据：`SandboxMode = auto|local|docker`；auto 在无 docker 时回落 local；hardening 仅 docker 模式生效。

### 13.4 Draft PR 交付

**文件：** `issue_fix_bot/publisher.py`、`platform/delivery_publisher.py`  
**函数：** `publish_changes` / `publish_delivery`  

证据：创建 PR 为 draft；delivery 支持 dry_run。

### 13.5 Webhook 范围

**文件：** `issue_fix_bot/webhook.py`  
**函数：** `verify_signature`, `decide_webhook_action`  

证据：验签 + 以 `issue_comment` 为主的决策（配 `github_events.detect_bot_mode`）。

### 13.6 平台数据模型

**文件：** `issue_fix_bot/platform/db.py`  
**符号：** `SCHEMA`  

证据：§6 所列全量表 `CREATE TABLE`；`PRAGMA foreign_keys = ON`。

### 13.7 队列与 worker

**文件：** `issue_fix_bot/queue.py`, `redis_queue.py`, `cli.py`（`queue worker`）  
**函数：** `run_worker` 等  

证据：inflight、attempts、lease；CLI 子命令 `queue worker`。

### 13.8 成本硬停

**文件：** `issue_fix_bot/platform/cost_manager.py`, `issue_fix_bot/cost.py`, `dispatch.py`  
证据：日预算 enforce；agent `cost_limit`；dispatch 前限额检查（见对应测试 `test_platform_cost_budget.py`、`test_cost.py`）。

### 13.9 版本与定位

**文件：** `pyproject.toml` L1–6；`issue_fix_bot/__init__.py`；`README.md`  

证据：`version = "0.1.0"`；description「maintainer-triggered GitHub Issue to Draft PR bot」；双路径说明。

### 13.10 无法确认项（禁止猜测当已实现）

| 项 | 标注 |
| --- | --- |
| 生产环境是否默认强制 docker | **无法确认**（取决于部署配置；代码默认可 local） |
| 完整 GitHub Issue↔Requirement 实时双向同步服务 | **无法确认 / 视为未完整实现**（有 source 字段与平台需求，未见完整同步服务） |
| 多 Agent 协商协议 | **未实现** |
| 商业计费 | **未实现** |
| 本次调研的实时测试通过率 | **无法确认**（按任务要求未跑副作用测试） |

---

## 附录：调研交付索引

| 文件 | 内容 |
| --- | --- |
| 本文件 | 第 1～13 节完整技术调研 |
| PROJECT_STRUCTURE.md | 目录与模块职责 |
| FEATURE_IMPLEMENTATION_MATRIX.md | 功能状态矩阵与分项 |
| ARCHITECTURE_DIAGRAMS.md | 架构 / 流程 / ER Mermaid |
| GAP_ANALYSIS.md | 与 AI Native 平台目标差距与演进建议 |

**结束语：** Issue Fix Bot V1 是一个**可运行的自托管 Issue/CI→Draft PR 系统**，并已长出较完整的**平台控制面骨架**；执行核心仍是 **mini-swe 单 Agent**。后续产品化应在保留双路径契约的前提下，优先补齐隔离策略、审批闸门与真修复交付闭环，而不是重写技术栈。
