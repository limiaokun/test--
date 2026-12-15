# Issue Fix Bot — 架构图 / 业务流程图 / ER 图

> 依据当前源码绘制。图中模块均能在仓库中找到对应实现。

## 1. 整体系统架构

```mermaid
flowchart TB
  subgraph Clients
    GH[GitHub: Issues/PR/Actions/App]
    Browser[运维控制台 SPA]
  end

  subgraph Host["自托管主机 / Compose"]
    Nginx[Nginx 可选]
    Console["console serve\nissue_fix_bot.console +\nplatform.http_api"]
    Worker["queue worker\nrun_worker"]
    SQLite[(SQLite\nplatform.sqlite3)]
    FileQ[(文件队列\n.issue-fix-bot/queue)]
    Redis[(Redis 可选)]
    FS[产物/日志/租约文件]
  end

  subgraph Exec["Agent 执行环境"]
    MSA[mini-swe-agent DefaultAgent]
    Sandbox[sandbox local 或 docker]
    LLM[LiteLLM → Provider API]
  end

  Browser --> Nginx --> Console
  Browser --> Console
  GH -->|OAuth / App / Webhook / API| Console
  GH -->|repository_dispatch / GHA| Worker
  Console --> SQLite
  Console -->|enqueue| FileQ
  Console -->|enqueue| Redis
  Worker --> FileQ
  Worker --> Redis
  Worker --> MSA
  MSA --> Sandbox
  MSA --> LLM
  Worker --> SQLite
  Worker --> FS
  Console --> FS
  Worker -->|Draft PR / comments| GH
```

## 2. 前端 / 后端 / 数据库 / 队列 / Agent 关系

```mermaid
flowchart LR
  SPA[frontend React] -->|fetch credentials| API[platform.http_api]
  API --> Store[platform.store]
  Store --> DB[(SQLite)]
  API --> RA[runtime_adapter.execute_agent_instance]
  RA --> Q[JobQueue file/redis]
  Q --> W[queue.run_worker]
  W --> ER[execution_runner / CLI agent]
  ER --> AR[agent_runner.run_agent]
  AR --> MSA[mini-swe-agent]
```

## 3. 核心业务数据流（平台 Delivery）

```mermaid
sequenceDiagram
  participant U as 用户/SPA
  participant API as http_api
  participant S as store
  participant O as orchestrator/runtime
  participant Q as queue
  participant W as worker/agent
  participant I as integration_manager
  participant D as delivery_publisher
  participant GH as GitHub

  U->>API: POST /api/requirements
  API->>S: create requirement
  U->>API: POST /api/plans
  API->>S: create_development_plan + policy
  U->>API: POST /api/orchestrations
  API->>S: create_orchestration_run + assignments
  U->>API: POST .../start
  API->>O: start_ready_assignments
  O->>Q: enqueue jobs
  Q->>W: process (可选真正跑模型)
  U->>API: POST /api/integrations + collect/apply
  API->>I: path_plan 或 artifact patch
  U->>API: POST .../quality + deliver
  U->>API: POST /api/deliveries/{id}/publish
  API->>D: clone/apply/push/create draft PR
  D->>GH: Pull Request draft=true
```

---

## 4. 流程一：GitHub Issue 触发自动修复

**入口：**

- Actions：`.github/workflows/issue-fix.yml` → CLI `prepare` → `agent` → `publish`
- 自托管：`webhook.decide_webhook_action` → `dispatch` → queue → worker

```mermaid
flowchart TD
  A[issue_comment 含 @bot fix] --> B{webhook.verify_signature}
  B -->|fail| X[拒绝]
  B -->|ok| C[decide_webhook_action]
  C -->|mode=fix| D[plan_dispatch allowlist+cost]
  D -->|allowed| E[enqueue repository_dispatch / 本地 queue]
  E --> F[prepare: 权限/配置/RunContext]
  F --> G[agent_runner.run_agent]
  G --> H{tests + artifact_validate}
  H -->|ok| I[publisher.publish_changes Draft PR]
  H -->|fail| J[写失败产物/评论路径视配置]
```

关键函数：

- `issue_fix_bot.webhook.verify_signature` / `decide_webhook_action`
- `issue_fix_bot.dispatch.plan_dispatch`
- `issue_fix_bot.prepare`（CLI `_prepare`）
- `issue_fix_bot.agent_runner.run_agent`
- `issue_fix_bot.publisher.publish_changes`

## 5. 流程二：Agent 接收任务、分析、生成修改

```mermaid
flowchart TD
  C[RunContext] --> E[create_environment local/docker]
  E --> P[写入 sandbox-policy.json]
  P --> M[LitellmModel + DefaultAgent]
  M --> T[build_task prompts]
  T --> R[agent.run]
  R --> G[generate_patch]
  G --> V[validate_execution_artifacts]
  V --> Te[_run_tests test_command]
```

关键：`agent_runner.run_agent`、`sandbox.create_environment`、`patch.generate_patch`、`artifact_validate.validate_execution_artifacts`。

**说明：** 执行层是 **单 Agent**（一个 DefaultAgent 会话）。平台 Orchestrator 只负责任务→角色分配与入队，不是多 Agent 同会话协作。

## 6. 流程三：Patch 检查、应用、测试、PR

```mermaid
flowchart TD
  Patch[changes.patch] --> Pol[validate_changed_paths / artifact_validate]
  Pol --> Test[test_command]
  Test -->|pass| Pub[publish_changes]
  Pub --> Apply[apply_patch on clean worktree]
  Apply --> Push[git push branch]
  Push --> PR[create_pull_request draft=True]
```

平台路径另有：`integration_manager.apply_integration_patches` → `create_draft_delivery` → `delivery_publisher.publish_delivery`。

## 7. 流程四：CI 失败自动修复

```mermaid
flowchart TD
  CI[workflow_run failure / ci-fix workflow] --> Prep[prepare_ci → mode=ci_fix]
  Prep --> Agent[agent_runner]
  Agent --> Pub[publisher Draft PR]
```

关键：`prepare_ci.py`、`cli._prepare_ci`、`.github/workflows/ci-fix.yml`。

## 8. 流程五：控制台查看与管理任务

```mermaid
flowchart TD
  Login[OAuth /api/auth/*] --> Dash[/dashboard overview]
  Dash --> Tasks[/tasks TaskDrawer]
  Tasks --> API["/api/tasks* cancel/retry/recover/sync-artifacts"]
  Dash --> Orch[编排/集成/Delivery 页面]
  Orch --> PlatformAPI[platform routes]
  Dash --> Mon[监控: worker/queue/sandbox 心跳]
```

入口：`frontend/src/pages/*` + `platformApi.ts`；服务端 `console.serve_console` 挂载静态资源并转发 `handle_platform_request`。

---

## 9. 数据库 ER 图（核心实体）

SQLite；权威 schema：`issue_fix_bot/platform/db.py` 中 `SCHEMA`。

```mermaid
erDiagram
  users ||--o{ memberships : has
  tenants ||--o{ memberships : has
  tenants ||--o{ sessions : has
  tenants ||--o{ projects : has
  tenants ||--o{ repositories : binds
  tenants ||--o{ github_installations : installs
  projects ||--o{ requirements : owns
  projects ||--o{ development_plans : owns
  projects ||--o{ decisions : owns
  requirements ||--o| development_plans : plans
  development_plans ||--o{ plan_tasks : decomposes
  development_plans ||--o{ orchestration_runs : orchestrates
  orchestration_runs ||--o{ orchestration_assignments : assigns
  agent_templates ||--o{ agent_template_versions : versions
  agent_templates ||--o{ agent_instances : instantiates
  orchestration_assignments }o--|| agent_instances : uses
  agent_instances ||--o{ agent_executions : runs
  agent_executions ||--o| sandbox_instances : sandboxed
  orchestration_runs ||--o{ integration_runs : integrates
  integration_runs ||--o{ integration_patches : patches
  integration_runs ||--o{ delivery_records : delivers
  integration_runs ||--o{ quality_runs : gates
  tenants ||--o{ tasks : tracks
  tasks ||--o{ task_attempts : attempts
  tasks ||--o{ task_artifacts : artifacts
  tenants ||--o{ provider_configs : models
  tenants ||--o{ audit_logs : audits
  tenants ||--o{ usage_records : costs
  tenants ||--o{ skills : skills
  skills ||--o{ skill_versions : versions
  workflow_definitions ||--o{ workflow_versions : versions
  workflow_definitions ||--o{ workflow_runs : runs
  workflow_runs ||--o{ workflow_steps : steps
  project_contexts ||--o{ context_versions : versions
```

## 10. 文件/内存中的数据（非 SQLite）

| 数据 | 位置 |
| --- | --- |
| 队列 Job | `.issue-fix-bot/queue` 或 Redis |
| Worker/Webhook/Sandbox 心跳与租约 | `.issue-fix-bot/*.json` / `sandbox-leases/` |
| 成本 ledger（Actions 路径） | 仓库/配置相关 cost 文件逻辑见 `cost.py` |
| Bot/Fleet 配置 | `.github/issue-fix-bot.yml`、fleet yml |
| Session | SQLite `sessions` + HttpOnly Cookie |
| 加密 API Key | SQLite `provider_configs.api_key_encrypted` |
