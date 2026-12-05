# 产品能力对照

对照：`docs/FEATURES.md`、`docs/PRODUCT_TECHNICAL_ROADMAP.md`、`docs/SECURITY_RELIABILITY_PLAN.md`、当前源码。  
状态：`已实现` / `部分` / `缺失`。

> 更新说明：Phase 0–4 已落地；本表按当前源码校准（登录/绑仓/任务/模型配置/GHA 产物同步）。

## 核心 Agent 链路

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| fix / explain / review / ci_fix | 已实现 | `cli.py`、`prepare*.py`、`agent_runner.py`、workflows |
| Draft PR / reply | 已实现 | `publisher.py`、`cli.py` publish/reply |
| Fleet 策略 | 已实现 | `fleet.py`、`dispatch.py` |
| Webhook 签名 + dispatch | 已实现 | `webhook.py` |
| Queue file/redis | 已实现 | `queue.py`、`redis_queue.py` |
| 成本限额 | 已实现 | `cost.py`、config `cost_limit`/`daily_cost_limit`；平台 `provider_configs` 可覆盖 |
| Docker 沙箱 | 已实现 | `sandbox.py` 隔离 + lease；默认 `network=none`、cap-drop、只读根、资源上限；命令黑名单加固 |

## 运维控制台

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| SPA 多页 + `/api/status` | 已实现 | `frontend/`、`console.py` |
| Operator token 鉴权 | 已实现 | `auth.py` |
| 用户登录（OAuth） | 已实现 | `/api/auth/*`、`Login`/`Onboarding` |
| Session Cookie | 已实现 | `session.py` + HttpOnly cookie |
| 引导式 onboarding | 已实现 | `Onboarding.tsx` + `/api/auth/me` 引导状态 |
| 仓库绑定持久化 | 已实现 | 平台 `repositories` + SPA 绑仓；有启用绑仓时 `plan_dispatch` 走平台 allowlist |
| Dashboard / Costs / Monitoring 平台真数据 | 部分 | `/api/overview` 聚合 tasks/绑仓/产物成本；队列/Fleet 仍可作辅助 |

## 产品平台

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| users / tenants / memberships | 已实现 | `platform/db.py`、`store.py` |
| GitHub OAuth 登录 | 已实现 | `oauth.py`、`/api/auth/*` |
| GitHub App Installation 入库 | 已实现 | `github_installations` + install callback |
| 仓库选择与绑定 | 已实现 | `/api/repositories*`、`Repositories.tsx` |
| 业务 API 按 tenant 隔离 | 已实现 | session → tenant；tasks/settings/repos 均按 tenant |
| 统一 tasks 表 / 产物库 | 已实现 | `tasks`/`task_attempts`/`task_artifacts` + `/api/tasks*`；本地索引 + `POST .../sync-artifacts` 拉 GHA |
| provider_configs 模型配置 | 已实现 | `/api/settings/model` + Onboarding/设置；Key Fernet 加密；enqueue 合并 model 到 payload |
| 控制台 overview / 成本聚合 | 已实现 | `/api/overview`（任务计数、异常、按仓/模式/模型成本） |
| audit_logs | 已实现 | `audit_logs` 表；登录/退出/绑仓/模型/cancel/retry/sync 落库；`GET /api/audit-logs` + SPA `/audit` |
| Worker 心跳接口 | 已实现 | `ops/worker_heartbeat.py`；`run_worker` 写入；`/api/status.worker` + overview.health.worker |
| 队列 drain | 已实现 | `POST /api/queue/drain-pending`；Queue 页确认后清空排队/失败 |
| 队列 / 沙箱租约回收 | 已实现 | `queue.lease_*` + `ops/sandbox_lease`；`POST /api/queue/reclaim-stale`；Monitoring 探活 + 回收按钮 |
| Webhook 探活 | 已实现 | `ops/webhook_heartbeat.py`；投递/listener 心跳；`/api/status.webhook` + overview.health.webhook；Monitoring 展示 |

## 已完成阶段（摘要）

1. **Phase 1** — SQLite 平台库、OAuth+Session、App 安装、仓库绑定、SPA 登录/引导  
2. **Phase 2** — 统一 tasks、产物索引、cancel/retry、Tasks UI  
3. **Phase 3** — provider_configs、设置/引导写 Key、enqueue 合并模型  
4. **Phase 4** — GHA run 匹配 + artifact zip 同步  
5. **控制台真数据** — `/api/overview` + Dashboard/Costs/Monitoring  
6. **Worker / 队列运维** — 心跳、失败原因列、drain  
7. **audit_logs** — 变更审计 + 控制台只读列表  
8. **沙箱 / 队列租约** — sandbox lease、queue lease、reclaim-stale、Monitoring 健康  
9. **Webhook 探活** — listener 心跳 + 最近投递记录 + Monitoring  
10. **沙箱安全加固** — 网络默认拒绝、容器加固参数、命令黑名单扩展  
11. **补丁路径加固** — 符号链接/硬链接/盘符穿越校验  
12. **任务级恢复** — 过期租约释放 / 重新入队 + 控制台接管  
13. **非 root + 路径竞态** — sandbox `--user`；publish apply 后路径再校验  

## 可靠性修补

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| Fleet 成本查询熔断 | 已实现 | `GitHubClient(retry=0)`；ledger 不再优先 Search API；`collect_fleet_status` 失败熔断 + 8s 预算；`create_if_missing=False` |
| 队列租约超时回收 | 已实现 | `assign_lease`/`reclaim_expired_leases`；worker 循环与 `POST /api/queue/reclaim-stale` |
| 沙箱会话租约 | 已实现 | `ops/sandbox_lease.py`；agent 起止挂钩；overview/status.sandbox |
| Webhook 探活 | 已实现 | `ops/webhook_heartbeat.py`；serve/controlplane keeper；投递写入；Monitoring |
| 沙箱安全加固 | 已实现 | 默认网络拒绝；`--cap-drop ALL` / read-only / memory·cpu·pids；云元数据与提权命令黑名单；`sandbox-report` 记录加固项 |
| 补丁路径加固 | 已实现 | `normalize_repo_path` 拒绝对路径/盘符/UNC/ADS；`assert_path_within_repo` 拦符号链接逃逸与硬链接；大小写绕过 forbidden |
| 任务级恢复编排 | 已实现 | `platform/recovery.py`；`POST /api/tasks/{id}/recover` + `/api/tasks/recover-stale`；详情/列表带 lease；Monitoring 批量回收 |
| 非 root 容器用户 | 已实现 | `sandbox_user` 默认 `host`；Docker `--user`；hardening report 记录 |
| 补丁路径竞态复核 | 已实现 | `apply_patch` 前后校验；`verify_applied_paths` 比对 apply 后 worktree |

## 下一批候选项

（可靠性加深项已落地；如需再开产品能力可对照 FEATURES / 路线图新立项）
