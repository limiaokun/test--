# Issue Fix Bot

一个面向 GitHub 仓库的 Issue 机器人 MVP（单仓运行；可选多仓 fleet 策略）：

- `@bot fix this`：读取 Issue、修改代码、运行测试，并创建 Draft PR 供人工审查。
- `@bot explain`：只读分析代码，把结论回复到 Issue，不改仓库、不建 PR。
- `@bot review`：在 PR 评论触发只读审查，回复审查意见（不批准/合并）。
- CI 失败自动修复：监听名为 `CI` 的 workflow 在配置分支（默认 `main`）失败后，拉取失败日志、自动修复并开 Draft PR。
- CLI 健康检查：`issue-fix-bot ping` 输出 `pong`，`issue-fix-bot status` 输出 `ok`。

## 核心流程

1. `prepare` / `prepare-ci`：识别 Issue 触发或 CI 失败事件，校验权限/配置，生成运行上下文。
2. `agent`：在只读 GitHub 权限的独立作业中运行 `mini-swe-agent`。
   - `fix` / `ci_fix`：生成补丁并执行测试。
   - `explain`：只读检查代码并产出分析文本；若工作区被改动则失败。
3. 收尾作业按模式分流：
   - `publish`（`fix` / `ci_fix`）：校验补丁、推送分支并创建 Draft PR。
   - `reply`（`explain` / `review`）：把分析或审查结果发回评论。

Agent 作业不接收 GitHub 写令牌，checkout 不持久化凭据，Shell 命令会移除名称包含 `KEY`、`TOKEN`、`SECRET`、`PASSWORD`、`CREDENTIAL` 的环境变量，命令输出也会在返回模型前脱敏。

## 本地开发

要求 Python 3.11+ 和 uv。

```bash
uv sync --all-extras --dev
cp .env.example .env
# 在 .env 中填写 DEEPSEEK_API_KEY
uv run issue-fix-bot --help
uv run issue-fix-bot status
uv run ruff check .
uv run pytest
```

默认模型为 `deepseek/deepseek-flash`。DeepSeek 官方 API 使用 `deepseek-flash` 别名，当前映射到 DeepSeek-V4.1-Flash-1017；LiteLLM 需要 provider 前缀。本地 `.env` 会覆盖同名环境变量，GitHub Actions 中仍从 Secrets 注入密钥。

### 本地代理（Windows）

若系统已开 HTTP 代理但 `git` / 部分 CLI 仍连不上 GitHub，可在当前终端临时注入（不要写进仓库配置）：

```powershell
$env:HTTP_PROXY = "http://127.0.0.1:<port>"
$env:HTTPS_PROXY = "http://127.0.0.1:<port>"
git fetch origin
git push origin HEAD
```

`<port>` 以本机代理软件为准（例如系统代理里的 `127.0.0.1:xxxxx`）。PowerShell 的 `Invoke-WebRequest` 会走系统代理，`git` 默认不一定会。

## 仓库配置

在目标仓库根目录创建 `.github/issue-fix-bot.yml`：

```yaml
model: deepseek/deepseek-flash
fallback_models:
  - deepseek/deepseek-chat
mode_models:
  explain: deepseek/deepseek-flash
  review: deepseek/deepseek-flash
test_command: uv run pytest
allowed_paths:
  - "src/**"
  - "tests/**"
forbidden_paths:
  - ".git/**"
  - ".github/workflows/**"
  - ".github/issue-fix-bot.yml"
  - ".env"
  - ".env.*"
max_steps: 30
timeout_seconds: 1800
cost_limit: 3.0
daily_cost_limit: 10.0
sandbox: auto
sandbox_image: issue-fix-bot-sandbox:ci
sandbox_network: bridge
max_patch_bytes: 2000000
```

`model` 是默认主模型；`mode_models` 可为 `fix` / `explain` / `review` / `ci_fix` 单独指定主模型；`fallback_models` 在限流、超时、连接类错误时按顺序切换。CLI `--model` 会插到候选链最前。

`cost_limit` 限制单次 Agent 运行成本；`daily_cost_limit` 限制近 24 小时累计成本（设为 `null` 可关闭）。每次运行结束后会把成本写入仓库内的 `[issue-fix-bot] cost ledger` Issue，并在 Issue 评论 / Draft PR 中展示本次费用与实际模型。

`sandbox` 控制 Agent shell 隔离：`auto` 在 Linux + Docker 可用时使用容器，否则回退本地；`local` 强制本机；`docker` 强制容器（需预先构建 `sandbox_image`）。容器内只挂载仓库目录，不转发密钥环境变量，并拦截 `sudo` / `docker` / 管道执行远程脚本等危险命令。

## GitHub Actions

1. 将本项目的 `issue_fix_bot/`、`pyproject.toml`、`uv.lock`、`README.md`、`.github/workflows/` 和 `.github/actions/` 复制到目标仓库。
2. 在仓库 Secrets 中添加 `DEEPSEEK_API_KEY`。
3. （可选）配置 GitHub App 凭证，见下方「GitHub App」。
4. 确认仓库允许运行 GitHub Actions。
5. 维护者在 Issue 中评论 `@bot fix this` 或 `@bot explain`；在 PR 中评论 `@bot review`。

工作流按模式隔离权限：`fix` 走 `prepare → agent → publish`；`explain` / `review` 走 `prepare → agent → reply`；CI 失败走独立的 `CI Fix Bot`（`prepare-ci → agent → publish`）。发布作业使用 App installation token（若已配置）或 `GITHUB_TOKEN` 推送 `bot/issue-<编号>` 或 `bot/ci-<sha>` 分支并创建 Draft PR，不会自动合并。为避免循环，`bot/**` 分支上的 CI 失败不会再次触发自动修复。`@bot review` 只发表审查评论，不会批准或合并 PR。

## GitHub App（可选）

未配置 App 时行为与从前一致，继续使用 `secrets.GITHUB_TOKEN`。配置后，`prepare` / `publish` / `reply` 会优先使用 App installation token，便于后续多仓安装与更清晰的权限边界。

1. 在 GitHub 创建 GitHub App（Repository permissions 建议）：
   - Contents: Read and write
   - Issues: Read and write
   - Pull requests: Read and write
   - Actions: Read（CI 修复拉日志需要）
2. 生成并下载 Private Key；记下 App ID。
3. 将 App 安装到目标仓库。
4. 在仓库 Secrets 中添加：
   - `ISSUE_FIX_BOT_APP_ID`
   - `ISSUE_FIX_BOT_APP_PRIVATE_KEY`（PEM 全文；多行可保留，或把换行写成 `\n`）
   - （可选）`ISSUE_FIX_BOT_APP_INSTALLATION_ID`；本地若无此值，需同时提供 `GITHUB_REPOSITORY=owner/repo` 以便自动查找安装。

本地也可不设 `GITHUB_TOKEN`，只靠上述 App 环境变量调用 API。

## 多仓库（最小版）

仍按「每仓一份 Actions」运行；可选的 fleet 文件提供统一默认值与按仓覆盖：

1. 参考 [`.github/issue-fix-bot.fleet.example.yml`](.github/issue-fix-bot.fleet.example.yml)，复制为 `.github/issue-fix-bot.fleet.yml`。
2. 合并顺序：`BotConfig` 默认值 → `fleet.defaults` → 本仓 `.github/issue-fix-bot.yml` → `repositories.<owner/name>.settings`。
3. `repositories.<name>.enabled: false` 或 `require_allowlist: true`（未列入则停用）会让 `prepare` / `prepare-ci` 直接跳过。

运维命令（需 App 凭证）：

```bash
uv run issue-fix-bot repos list
uv run issue-fix-bot repos show owner/repo
uv run issue-fix-bot repos show owner/repo --fleet path/to/issue-fix-bot.fleet.yml
uv run issue-fix-bot fleet status
uv run issue-fix-bot fleet status --skip-costs
```

`repos list` / `fleet status` 列出 App 安装仓库与 fleet 启停；`fleet status` 还会汇总各仓近 24h 成本（以及可选的 `fleet_daily_cost_limit`）。各仓 Agent 仍在目标仓库的 Actions 中执行。

## App Webhook 与中央调度（可选）

默认仍可用 Actions 的 `issue_comment` 触发。若已配置 GitHub App，也可把 App Webhook 指到中继：

1. 校验签名并识别 `@bot …` 触发
2. 按 fleet（allowlist / `enabled`）决定是否放行
3. 用**该仓**的 App installation token 发起 `repository_dispatch`（`issue-fix-bot`）
4. 目标仓 `Issue Fix Bot` 工作流接手；`prepare` 按评论 ID 去重

配置步骤：

1. 在 GitHub App 设置 Webhook URL（例如 `https://<host>/webhook`）与 Secret。
2. 订阅 `Issue comment` 事件（建议同时保留 `Ping`）。
3. 在中继环境设置：
   - `ISSUE_FIX_BOT_WEBHOOK_SECRET`
   - `ISSUE_FIX_BOT_APP_ID` + `ISSUE_FIX_BOT_APP_PRIVATE_KEY`（推荐；按仓自动换 installation token）
4. 启动中继（可挂 fleet 文件）：

```bash
uv run issue-fix-bot webhook serve --host 0.0.0.0 --port 8787 --fleet .github/issue-fix-bot.fleet.yml
uv run issue-fix-bot webhook verify --body body.json --signature "sha256=..." --secret "$SECRET"
uv run issue-fix-bot webhook handle --body body.json --signature "sha256=..." --event issue_comment --dry-run
```

本地可用 ngrok 等把 `8787` 暴露为 HTTPS。`--dry-run` 只解析/门禁，不真正 `repository_dispatch`。

### 任务队列（削峰 / 重试）

在 fleet 中打开队列后，webhook 只负责入队，由独立 worker 限流并发并重试。默认文件后端；可切 Redis：

```yaml
queue_enabled: true
queue_backend: file  # or redis
queue_directory: .issue-fix-bot/queue
# queue_backend: redis
# queue_redis_url: redis://127.0.0.1:6379/0   # or ISSUE_FIX_BOT_REDIS_URL
# queue_redis_prefix: issue-fix-bot
queue_max_inflight: 2
queue_max_attempts: 3
queue_retry_backoff_seconds: 5.0
```

```bash
uv sync --extra redis   # 仅 Redis 后端需要
uv run issue-fix-bot queue status
uv run issue-fix-bot queue worker
uv run issue-fix-bot queue worker --once
```

同一 `X-GitHub-Delivery` 只会入队一次。文件队列默认写在 `.issue-fix-bot/queue/`（已在 `.gitignore`）。

## 本地 Web 控制台（最小版）

只读运维面板，展示 fleet 启停/成本与队列任务；默认只监听本机：

```bash
uv run issue-fix-bot console serve
# 启用鉴权（浏览器弹 Basic；API 用 Bearer / X-Operator-Token）：
# export ISSUE_FIX_BOT_CONSOLE_TOKEN=...
uv run issue-fix-bot console serve --token-env ISSUE_FIX_BOT_CONSOLE_TOKEN --operator alice
# http://127.0.0.1:8788/
# JSON: http://127.0.0.1:8788/api/status
```

页面可触发一次 `queue worker --once`。`/health` 始终公开。公网部署请配合 TLS/反向代理。

## 多租户控制面（托管式最小版）

单进程同时提供：按租户 Webhook、租户控制台、后台 queue worker。参考 [`.github/issue-fix-bot.controlplane.example.yml`](.github/issue-fix-bot.controlplane.example.yml)：

```bash
cp .github/issue-fix-bot.controlplane.example.yml .github/issue-fix-bot.controlplane.yml
# 为每个 tenant 配置 webhook_secret_env / app_*_env，并导出对应环境变量
uv run issue-fix-bot controlplane serve --config .github/issue-fix-bot.controlplane.yml
```

路由：

- `GET /`：租户列表
- `POST /t/<tenant>/webhook`：该租户 App Webhook
- `GET /t/<tenant>/`：该租户运维控制台
- `GET /t/<tenant>/api/status`：JSON 状态

每个 GitHub App 把 Webhook URL 指到对应 `/t/<tenant>/webhook`（只校验 GitHub 签名）。控制台/索引页可通过 `operators` 配置多操作员 token。这仍是自托管进程，不是商业 SaaS；TLS 请自行用反向代理补齐。

## 手动运行 Agent

```bash
uv run issue-fix-bot agent \
  --context .issue-fix-bot/run-context.json \
  --repo-root . \
  --output-dir .issue-fix-bot/run
```

输出包括：

- `changes.patch`：可审查补丁
- `agent-result.json`：Agent、测试和改动文件摘要
- `cost-report.json`：本次成本与配额摘要
- `sandbox-report.json`：实际使用的沙箱模式
- `model-report.json`：选用模型与 failover 记录
- `agent-log.json`：脱敏后的 Agent 轨迹

补丁生成时会自动排除 `__pycache__`、`.pytest_cache`、`.ruff_cache`、构建产物和本地运行目录，避免测试产生的文件进入 PR。

本地运行时建议把 `.issue-fix-bot/` 加入目标仓库的 `.gitignore`，或把 `--output-dir` 指向仓库外的目录。

## 安全边界

- Issue 标题、正文和评论都视为不可信数据，不能覆盖系统指令。
- 禁止修改工作流、Git 元数据、环境文件和机器人配置。
- 无权限用户（包括 GitHub 返回 404 的仓库外用户）会收到拒绝评论，不会启动 Agent。
- 补丁在发布作业中会再次校验路径策略。
- 测试失败时不会创建 PR，并在 Issue 中说明失败原因和脱敏后的测试输出。
- Agent 默认优先在 Docker 沙箱中执行命令；本地模式仍不是严格沙箱。只应在一次性目录、容器或临时 CI runner 中运行，不要指向不可信的自托管 runner。

## 不做

- 自动合并或部署
- 商业托管 SaaS / 完整账号体系（自托管 token 多操作员鉴权已提供最小版）
- SQS/云厂商队列 SaaS（可选 Redis 队列后端已提供最小版）
- 多 Agent 协作
- Kubernetes 和生产监控

详细范围见 [MVP_SCOPE.md](MVP_SCOPE.md)。
