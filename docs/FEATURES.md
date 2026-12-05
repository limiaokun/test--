# Issue Fix Bot — 功能清单

> 用途：梳理「现在有什么 / 子能力是什么 / 怎么用 / 明确没有什么」。  
> 依据仓库当前实现与文档（非商业 SaaS）。  
> 生成参考提交：以本地 `main`/工作区为准。

---

## 0. 一句话定位

**维护者触发的 GitHub Issue/PR/CI 机器人**：按命令修代码、解释代码、审查 PR，或修失败的 CI；改动只以 **Draft PR** 或 **评论回复** 落地，不自动合并。

可选叠加：**GitHub App、多仓 fleet 策略、Webhook 中央调度、文件/Redis 队列、本地 Web 控制台、多租户控制面、操作员 token 鉴权**。

---

## 1. 触发与运行模式

### 1.1 `@bot fix this`（修复）

| 子能力 | 说明 |
| --- | --- |
| 触发 | Issue 评论含触发词 |
| 流程 | `prepare` → `agent` → `publish` |
| 产出 | 分支 `bot/issue-<编号>` + **Draft PR** |
| 权限 | 评论者需仓库写权限；机器人评论忽略 |
| 状态评论 | 已受理 / 失败原因 / 费用脚注等 |

### 1.2 `@bot explain`（说明）

| 子能力 | 说明 |
| --- | --- |
| 触发 | Issue 评论 |
| 流程 | `prepare` → `agent` → `reply` |
| 产出 | Issue 下分析评论；**不改仓、不开 PR** |
| 约束 | 工作区若被改动则失败 |

### 1.3 `@bot review`（评审）

| 子能力 | 说明 |
| --- | --- |
| 触发 | **PR** 评论（非普通 Issue） |
| 流程 | `prepare` → `agent` → `reply` |
| 产出 | 审查意见评论 |
| 不做 | 不批准、不合并 PR |

### 1.4 CI 失败自动修复（`ci_fix`）

| 子能力 | 说明 |
| --- | --- |
| 触发 | 独立工作流监听名为 `CI` 的 workflow 失败（默认关注 `main` 等配置分支） |
| 流程 | `prepare-ci` → `agent` → `publish` |
| 产出 | 分支 `bot/ci-<sha>` + Draft PR |
| 防循环 | `bot/**` 分支上的 CI 失败不再触发 |

### 1.5 触发门禁（共用）

- 写权限校验（Owner / Member / Collaborator 等）
- 忽略 Bot 自己的评论
- 无权限：发拒绝评论，不跑 Agent
- fleet `enabled: false` / `require_allowlist`：直接跳过

---

## 2. 单次运行流水线（CLI / Actions 共用）

### 2.1 `prepare`

- 解析 Issue 评论事件，自动识别 `fix` / `explain` / `review`
- 可选 `--trigger` 强制单一触发词
- 校验权限与配置，生成 `RunContext`（含 Issue、评论、模型、mode 等）
- 评论 ID 去重，避免重复并发任务
- 在 Issue 下发「已受理」等状态

### 2.2 `prepare-ci`

- 校验失败的 `workflow_run`
- 拉取失败上下文，构建 `ci_fix` 运行上下文

### 2.3 `agent`

- 基于 `mini-swe-agent` + LiteLLM
- **fix / ci_fix**：改代码、跑测试、出补丁
- **explain / review**：只读分析，写出结论
- 产物目录（默认 `.issue-fix-bot/run`）常见文件：
  - `changes.patch`
  - `agent-result.json`
  - `cost-report.json`
  - `sandbox-report.json`
  - `model-report.json`
  - `agent-log.json`（脱敏轨迹）

### 2.4 `publish`（仅 fix / ci_fix）

- 再校验补丁路径策略
- 推送 bot 分支
- 创建 **Draft PR**（含 Issue/摘要/测试/费用信息）
- 测试失败则不开 PR，回写失败原因

### 2.5 `reply`（仅 explain / review）

- 把分析或审查结果发回 Issue/PR 评论
- 附费用等信息脚注

### 2.6 CLI 健康检查

| 命令 | 作用 |
| --- | --- |
| `issue-fix-bot ping` | 输出 `pong` |
| `issue-fix-bot status` | 输出 `ok` |

---

## 3. 仓库配置（`.github/issue-fix-bot.yml`）

| 配置项 | 作用 |
| --- | --- |
| `model` | 默认主模型 |
| `fallback_models` | 限流/超时/连接失败时按序切换 |
| `mode_models` | 按 mode（fix/explain/review/ci_fix）覆盖主模型 |
| `test_command` | Agent 执行的测试命令 |
| `allowed_paths` / `forbidden_paths` | 允许/禁止修改的路径 |
| `max_steps` / `timeout_seconds` | 步数与超时 |
| `cost_limit` | 单次运行费用上限 |
| `daily_cost_limit` | 近 24h 累计费用上限（`null` 可关） |
| `sandbox` | `auto` / `local` / `docker` |
| `sandbox_image` / `sandbox_network` | Docker 镜像与网络（默认 `none` 拒绝出站） |
| `sandbox_memory_mb` / `sandbox_cpus` / `sandbox_pids_limit` | 容器资源上限 |
| `sandbox_read_only_root` / `sandbox_forward_proxy` | 只读根文件系统；默认不转发宿主机代理 |
| `sandbox_user` | Docker `--user`（默认 `host`=当前 uid:gid；`none`=镜像默认） |
| `max_patch_bytes` | 补丁大小上限 |

合并顺序（有 fleet 时）：  
`BotConfig 默认` → `fleet.defaults` → 本仓 yml → `repositories.<owner/name>.settings`

---

## 4. 安全与隔离

| 子能力 | 说明 |
| --- | --- |
| 写权限隔离 | Agent Job 默认无 GitHub 写令牌；写操作在 publish/reply |
| 敏感路径 | 默认禁改 workflows、`.git`、配置、`.env` 等 |
| 环境脱敏 | Shell 去掉含 KEY/TOKEN/SECRET 等名的环境变量；输出脱敏 |
| 补丁二次校验 | publish 前再按路径策略检查 |
| Docker 沙箱 | 容器只挂仓库目录；拦 `sudo` / `docker` / 危险管道等 |
| 不自动合并 | Draft PR 需人工审查 |

---

## 5. 成本与配额

| 子能力 | 说明 |
| --- | --- |
| 单次限额 | `cost_limit` |
| 日限额 | `daily_cost_limit`；fleet 可有 `fleet_daily_cost_limit` |
| 台账 | 写入仓库内 `[issue-fix-bot] cost ledger` Issue |
| 展示 | Issue 评论 / Draft PR 脚注本次费用与实际模型 |
| 运维汇总 | `fleet status`、控制台「今日花费」 |

---

## 6. 模型路由

| 子能力 | 说明 |
| --- | --- |
| 主模型 | 配置或 CLI `--model`（插到候选链最前） |
| 按模式覆盖 | `mode_models` |
| Failover | `fallback_models` 遇限流/超时/连接类错误切换 |
| 报告 | `model-report.json` 记录选用与尝试链 |

---

## 7. GitHub App（可选）

| 子能力 | 说明 |
| --- | --- |
| Installation token | prepare/publish/reply 优先用 App token |
| 回退 | 未配置则用 `GITHUB_TOKEN` |
| 凭证 | `ISSUE_FIX_BOT_APP_ID` + `ISSUE_FIX_BOT_APP_PRIVATE_KEY`（可选 `INSTALLATION_ID`） |
| 建议权限 | Contents / Issues / PRs 读写；Actions 读（CI 日志） |

### 7.1 运维命令 `repos`

| 命令 | 作用 |
| --- | --- |
| `repos list` | 列出 App 已安装仓库 + fleet 启停 |
| `repos show owner/repo` | 打印该仓合并后的有效 Bot 配置 |

---

## 8. 多仓库 Fleet（可选）

配置：`.github/issue-fix-bot.fleet.yml`（示例见 `issue-fix-bot.fleet.example.yml`）

| 子能力 | 说明 |
| --- | --- |
| 全局默认 | `defaults` |
| 按仓覆盖 | `repositories.<owner/name>.settings` |
| 启停 | `enabled: true/false` |
| 白名单 | `require_allowlist: true` 时未列入即停用 |
| 队列相关 | `queue_*` 见第 10 节 |
| 成本 | 仓级 + `fleet_daily_cost_limit` |

| 命令 | 作用 |
| --- | --- |
| `fleet status` | 安装仓列表、启停、近 24h 成本汇总 |
| `fleet status --skip-costs` | 跳过成本查询 |

> 执行仍在**各目标仓自己的 Actions**里；fleet 管策略与调度门禁，不是远程替你跑 Agent。

---

## 9. App Webhook 与中央调度（可选）

| 子能力 | 说明 |
| --- | --- |
| 签名校验 | `X-Hub-Signature-256` + `ISSUE_FIX_BOT_WEBHOOK_SECRET` |
| 事件识别 | `issue_comment` → 识别 `@bot …` |
| Fleet 门禁 | allowlist / enabled 决定是否放行 |
| 派发 | 用**该仓** installation token 发 `repository_dispatch`（事件名 `issue-fix-bot`） |
| 去重 | 目标仓 `prepare` 按评论 ID 去重 |

| 命令 | 作用 |
| --- | --- |
| `webhook serve` | 本地监听（可配 ngrok） |
| `webhook verify` | 校验签名 |
| `webhook handle` | 解析并可选真正 dispatch；支持 `--dry-run` |

---

## 10. 任务队列（可选）

Webhook 开启队列后：**只入队**；由 worker 限流并发并重试。

| 子能力 | 说明 |
| --- | --- |
| 开关 | `queue_enabled` |
| 后端 | `file`（默认）或 `redis`（需 `--extra redis`） |
| 并发 | `queue_max_inflight` |
| 重试 | `queue_max_attempts` + `queue_retry_backoff_seconds` |
| 投递去重 | 同一 `X-GitHub-Delivery` 只入队一次 |
| 状态机 | pending → running → succeeded / failed → dead |

| 命令 | 作用 |
| --- | --- |
| `queue status` | 计数器 |
| `queue worker` | 持续消费 |
| `queue worker --once` | 最多处理一条后退出 |

文件队列目录默认：`.issue-fix-bot/queue/`（gitignore）。

---

## 11. 本地 Web 控制台（`console serve`）

默认：`http://127.0.0.1:8788/dashboard`  
前端工程：`frontend/`（构建产物 `frontend/dist`，由 console 同源托管）。  
联调启动：`powershell -File scripts/dev-console.ps1`（先 `npm run build` 再起后端）。  
开发热更新：终端 A `console serve --port 8788`，终端 B `cd frontend && npm run dev`（Vite 代理 `/api` `/health` → 8788）。

### 11.1 页面区块（按展示）

| 区域 | 干什么 |
| --- | --- |
| 顶栏 | 产品名、版本、生成时间（年月日时分）、操作者；**状态接口**、**刷新** |
| 修复概览 | 排队中 / 进行中 / 已放弃 / 今日花费 / 队列后端；队列开闭与并发 |
| 修复任务 | 每次自动修复一行：任务 ID、仓库、Issue、模式、状态、重试、更新时间、备注 |
| 推进一次 | 等价 `queue worker --once`；结果页内展示（非 alert） |
| 仓库覆盖 | 只读：哪些仓启用自动修复、花费/限额（需 App 凭证，否则报错） |

### 11.2 接口

| 路径 | 作用 |
| --- | --- |
| `GET /` | HTML 控制台 |
| `GET /api/status` | JSON 快照 |
| `POST /api/queue/worker-once` | 推进一次 |
| `GET /health` | 探活（公开） |

### 11.3 鉴权（可选）

- `--token-env` + `--operator`
- 浏览器 Basic；API 可用 Bearer / `X-Operator-Token`
- 支持多操作员 token 目录（见 auth 模块 / controlplane `operators`）

### 11.4 明确没有的前端能力

- 页面上**添加/删除监控仓库**
- 页面上改 fleet 启停或 YAML
- 实时拉 GitHub Issue/PR 详情页
- 商用登录 / 计费 / 组织成员管理

---

## 12. 多租户控制面（`controlplane serve`，自托管最小版）

配置示例：`.github/issue-fix-bot.controlplane.example.yml`

| 路由 | 作用 |
| --- | --- |
| `GET /` | 租户列表跳板 |
| `POST /t/<tenant>/webhook` | 该租户 App Webhook |
| `GET /t/<tenant>/` | 该租户控制台 |
| `GET /t/<tenant>/api/status` | 该租户 JSON |
| 后台 | 可带各租户 queue worker |

每租户自备 webhook secret / App 凭证环境变量。**不是**商业 SaaS。

---

## 13. GitHub Actions 工作流（随仓部署）

| 工作流/动作 | 作用 |
| --- | --- |
| `issue-fix.yml` | Issue/PR 评论触发的主流程（按 mode 分流 publish/reply） |
| `ci-fix.yml` | CI 失败自动修复 |
| `ci.yml` | 本仓库自身 CI |
| `resolve-github-token` action | 解析 App token 或回退 `GITHUB_TOKEN` |

部署方式：把 `issue_fix_bot/`、工作流、配置等拷到目标仓；Secrets 注入模型 Key（及可选 App 凭证）。

---

## 14. CLI 总表

```text
issue-fix-bot
├── ping / status
├── prepare [--trigger]
├── prepare-ci
├── agent
├── publish
├── reply
├── repos
│   ├── list
│   └── show <owner/repo>
├── webhook
│   ├── verify
│   ├── handle [--dry-run]
│   └── serve
├── fleet
│   └── status [--skip-costs]
├── queue
│   ├── status
│   └── worker [--once]
├── console
│   └── serve [--token-env] [--operator] [--skip-costs]
└── controlplane
    └── serve --config …
```

---

## 15. 明确不做（当前范围外）

- 自动合并 / 部署 / 发版 / 关 Issue
- 所有新 Issue 自动处理；任意自然语言命令
- 商业托管 SaaS、OAuth/SSO、组织级账号体系
- SQS 等云厂商队列 SaaS（文件 + Redis 除外）
- 多 Agent 协作、向量记忆、模型微调
- GitLab / 自建 Git、K8s、生产级监控平台
- 完整提示注入检测、VM 级沙箱
- 控制台内「添加仓库监控」类写配置 UI

---

## 16. 建议你梳理时用的分类标签

可按下面标签给功能打勾 / 排序优先级：

1. **核心修复链路**（1、2、3、4）
2. **只读分析**（explain / review）
3. **CI 修复**
4. **成本与模型**
5. **多仓策略（fleet）**
6. **中央 Webhook 调度**
7. **队列削峰**
8. **观察面（console / controlplane）**
9. **鉴权与多租户自托管**
10. **明确后置 / 不做**

---

## 17. 相关文档入口

| 文件 | 内容 |
| --- | --- |
| `README.md` | 使用说明与配置样例 |
| `docs/MVP_SCOPE.md` | MVP 范围、验收、已完成短线/长线候选 |
| `docs/design-plans/operator-console-interaction.md` | 控制台交互设计（自动修复可见性） |
| `.github/issue-fix-bot.fleet.example.yml` | Fleet / 队列配置样例 |
| `.github/issue-fix-bot.controlplane.example.yml` | 多租户控制面样例 |
