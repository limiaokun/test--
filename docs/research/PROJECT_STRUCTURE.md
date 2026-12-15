# Issue Fix Bot — 项目目录结构与模块职责

> 调研日期：2026-12-05 · 依据：当前仓库源码（只读）  
> 版本：`pyproject.toml` / `issue_fix_bot.__version__` = **0.1.0**

## 1. 顶层目录

| 路径 | 职责 |
| --- | --- |
| `issue_fix_bot/` | Python 主包：CLI 流水线 + 自托管平台 |
| `frontend/` | 运维控制台 SPA（React + Vite + Tailwind） |
| `tests/` | pytest 单测与平台 API 集成测（约 63 个测试文件） |
| `deploy/` | 安装/升级/备份/Compose/systemd/验收文档 |
| `docs/` | 产品/部署/Provider/App/Skills/Workflow 文档；`docs/research/` 为本调研包 |
| `examples/` | Bot/fleet 配置示例、Skill、Workflow schema、演示清单 |
| `scripts/` | `accept_install` / `accept_release` / `pack_release` 等验收与打包 |
| `.github/` | Actions 工作流（`issue-fix.yml`、`ci-fix.yml`、`ci.yml`）+ Issue/PR 模板 + Bot/fleet 示例配置 |
| `secrets/` | 部署密钥挂载点（仅 `.gitkeep`，真实密钥不入库） |
| `dist/` | `pack_release` 产出（gitignore） |
| `.issue-fix-bot/` | 运行时数据：SQLite、队列、日志、产物（gitignore） |

## 2. `issue_fix_bot/` 核心包

### 2.1 CLI / Actions 流水线（单 Agent 执行层）

| 文件 | 职责 |
| --- | --- |
| `cli.py` | 统一 CLI 入口：`prepare`/`prepare-ci`/`agent`/`publish`/`reply`/`queue`/`console`/`webhook`/`fleet`/`db`/`doctor` |
| `prepare.py` | Issue 评论触发：校验权限与配置，写出 `RunContext` |
| `prepare_ci.py` | CI 失败触发：构建 `ci_fix` 模式上下文 |
| `agent_runner.py` | 调用 **mini-swe-agent** `DefaultAgent` + `LitellmModel` 执行 fix/explain/review |
| `publisher.py` | 应用 patch、推分支、创建 **Draft PR** |
| `webhook.py` | Webhook 签名校验、`issue_comment` → dispatch 决策、简易 HTTP serve |
| `dispatch.py` | Fleet / 平台绑仓 allowlist、成本限额、repository_dispatch 计划 |
| `queue.py` / `redis_queue.py` | 文件队列或 Redis 队列；lease、重试、worker 循环 |
| `sandbox.py` / `sandbox_policy.py` | local/docker/auto 环境；权限 profile；Docker hardening |
| `patch.py` | 生成/检查/应用 patch；路径策略 |
| `artifact_validate.py` | EXE-026：patch/commit/bundle 校验 |
| `github_client.py` / `github_app.py` / `github_events.py` | GitHub API、App JWT/installation token、事件归一化 |
| `fleet.py` / `config.py` / `cost.py` / `model_routing.py` | 多仓策略、Bot 配置、成本账本与限额、模型 failover |
| `console.py` / `controlplane.py` / `auth.py` | 本地 HTTP 控制台；多租户 webhook 控制面；operator token |
| `prompts.py` / `models.py` / `permissions.py` / `process.py` | Prompt、Pydantic 模型、触发权限、进程与脱敏 |
| `ops/*.py` | worker/webhook/sandbox lease 心跳与租约文件 |

### 2.2 `platform/` 自托管平台层

| 文件 | 职责 |
| --- | --- |
| `db.py` | SQLite schema（全量 `CREATE TABLE`）与连接 |
| `migrate.py` | 迁移账本、backup/restore |
| `store.py` | 平台持久化仓储（大文件，几乎覆盖全部实体 CRUD） |
| `http_api.py` | 平台 REST 路由分发（session 鉴权） |
| `oauth.py` / `session.py` / `secrets.py` / `bootstrap.py` | OAuth、Cookie Session、Fernet 密钥、首个管理员 |
| `bindings.py` | 仓库绑定与 allowlist |
| `provider_config.py` | 租户模型 Provider 配置注入 payload |
| `policy.py` | 计划风险评级 → ALLOW / REQUIRE_APPROVAL / DENY |
| `orchestrator.py` | **Team Plan**：按 plan_tasks 分配角色/并行组（非运行时多 Agent 对话） |
| `agent_registry.py` | Agent 模板/版本/实例 |
| `runtime_adapter.py` | Agent Instance → 队列 Job（复用 CLI pipeline） |
| `execution_runner.py` / `execution_control.py` | 平台侧执行、取消/超时 |
| `sandbox_manager.py` | 平台 sandbox_instances 生命周期 |
| `integration_manager.py` | Patch 收集/应用/draft delivery |
| `delivery_publisher.py` | Delivery → Draft PR（含 dry_run） |
| `quality_manager.py` | 集成后 test_command 质量门 |
| `workflow_manager.py` | Workflow schema 校验与 run/step 推进 |
| `skill_manager.py` | Skill 解析/安全扫描/publish/grant |
| `context_scan.py` | 仓库上下文扫描 |
| `tasks.py` / `artifacts.py` / `gha_sync.py` | 统一任务表、产物索引、GHA artifact 同步 |
| `cost_manager.py` / `audit.py` / `overview.py` / `recovery.py` | 日预算硬停、审计、仪表盘聚合、任务恢复 |
| `health.py` / `setup_check.py` / `logging_setup.py` / `correlation.py` | 健康检查、doctor 级 setup、日志、trace |

## 3. `frontend/` 控制台

| 路径 | 职责 |
| --- | --- |
| `src/app/` | `App.tsx`、路由 |
| `src/pages/` | Dashboard、Login、Onboarding、Projects、Requirements、Context、Plans、Decisions、Agents、Skills、Orchestrations、Workflows、Integrations、Tasks、Repositories、Fleet、Queue、Monitoring、Audit、Costs、Settings |
| `src/lib/platformApi.ts` | 平台 API 客户端 |
| `src/lib/api.ts` | 状态/队列等 console API |
| `src/components/` | 布局、任务抽屉、模型设置表单、通用状态组件 |

构建产物通常放到 console 静态服务路径（`npm run build`）。

## 4. `deploy/` 部署

| 文件 | 职责 |
| --- | --- |
| `INSTALL.md` / `INIT.md` / `COMPOSE.md` / `README.md` / `UPGRADE.md` / `LOGGING.md` | 文档 |
| `install.sh` / `upgrade.sh` / `backup.sh` / `restore.sh` / `compose-up.sh` | 脚本 |
| `issue-fix-bot.service` / `issue-fix-bot-worker.service` | systemd |
| `docker-compose.yml`（仓库根）+ `compose.env.example` | Compose：console + worker + redis |
| `ACCEPTANCE.md` | REL-040～045 验收记录 |
| `env.production.example` | 生产环境变量模板 |

## 5. `.github/workflows`

| 工作流 | 用途（以文件为准） |
| --- | --- |
| `issue-fix.yml` | Issue 评论触发 prepare→agent→publish/reply |
| `ci-fix.yml` | CI 失败自动修复路径 |
| `ci.yml` | 仓库自身 CI（测试等） |

## 6. 运行时数据（非源码）

| 路径 | 内容 |
| --- | --- |
| `.issue-fix-bot/platform.sqlite3` | 平台库 |
| `.issue-fix-bot/queue/` | 文件队列 jobs |
| `.issue-fix-bot/logs/` | 应用日志 |
| `.issue-fix-bot/platform-artifacts/` | 任务产物 |
| `.issue-fix-bot/backups/` | SQLite / 全量备份 |
| `.issue-fix-bot/sandbox-policy.json`（工作区内） | 注入到 Agent 工作区的权限 profile |

## 7. 模块依赖关系（简化）

```
GitHub Actions / webhook
        │
        ▼
   prepare* → agent_runner → publisher/reply
        ▲           │
        │      sandbox/patch/cost
        │
queue worker ◄── runtime_adapter ◄── platform http_api/SPA
                     │
              SQLite platform.store
```

双路径：

1. **Actions 路径**：GHA 直接跑 CLI（可不启平台库）。
2. **平台路径**：SPA → `http_api` → Orchestration/Agent Instance → `runtime_adapter` 入队 → 同 CLI worker。
