# 本机 Agent 运行后端

Issue Fix Bot 现在支持两种执行方式：

- `api`：原有路径，mini-swe-agent + LiteLLM，需要 Provider API Key。
- 本机 CLI：直接调用本机已登录的编码 Agent，使用你自己的订阅/登录态，平台不保存 CLI 凭证。

首版支持在**平台所在机器**上执行；面向远程机器的 Runtime Daemon 尚未实现。

## 支持的 CLI

| ID | 命令 | 状态 |
| --- | --- | --- |
| `claude-code` | `claude` | 可用（非交互 `--print`） |
| `codex` | `codex` | 可用（`codex exec --sandbox`） |
| `cursor-agent` | `cursor-agent` | 可用（headless `-p`） |
| `deepseek-harness` | `dsh` | 可用（headless profile，提示词经 stdin；需要 DeepSeek 凭证） |
| `api` | — | 默认，API Key 模式 |

CLI 的 flag 会随版本变化。升级 CLI 后请先运行检测命令，并用实际版本 `--help` 校对
`backend_args`。

## 检测与配置

```bash
uv run issue-fix-bot runtime list
uv run issue-fix-bot runtime list --json
```

在目标仓库的 `.github/issue-fix-bot.yml` 中选择后端：

```yaml
agent_backend: claude-code
# 可选：覆盖可执行文件（默认从 PATH 查找）
# backend_command: C:\Tools\claude.exe
# 可选：完全覆盖该后端的参数
# backend_args: ["--print", "--output-format", "text"]
# 可选：覆盖权限模式占位符
# backend_permission_mode: acceptEdits
```

提示词默认通过 stdin 传给 CLI，不进入命令行参数。这样既能避免 Issue/PR
文本触发 Windows `.cmd` / `.bat` 的参数注入，也能避开命令行长度限制。若显式在
`backend_args` 中使用 `{prompt}`，该提示词会进入 argv；此时 Windows 批次启动器会被拒绝，
请去掉占位符改用 stdin，或把 `backend_command` 指向原生 `.exe`。

配置了 `backend_command` 时优先使用该命令，即使对应 CLI 不在 `PATH` 中也可以运行。

平台模式下也可以在控制台「设置 → 执行方式」中选择，配置会随任务 payload 下发。
`agent_backend` 为空或 `api` 时走原有 API 路径，旧配置无需修改。

## 为什么显示 `no-login` / 未登录

`runtime list` 和设置页会调用各 CLI 自己的状态命令；下列情况表示**程序已安装，但没有可用凭证**，
不是适配器没有实现：

| CLI | 检查命令 | 解决方式 |
| --- | --- | --- |
| Claude Code | `claude auth status` | `claude auth login`（浏览器）；或 `claude setup-token` 生成长期 token 后设置 `CLAUDE_CODE_OAUTH_TOKEN`；或设置 `ANTHROPIC_API_KEY` |
| Codex | `codex login status` | `codex login`；或 `codex login --with-api-key`；或设置 `CODEX_API_KEY` / `OPENAI_API_KEY` |
| Cursor Agent | `cursor-agent status` | `cursor-agent login`；或设置 `CURSOR_API_KEY` |
| DeepSeek Harness | 检查 `DEEPSEEK_API_KEY` | 在启动环境设置 `DEEPSEEK_API_KEY`，或在 DSH 的 Models 设置中保存 |

DeepSeek Harness 0.2.x 的 headless 不认 `--permission-mode` 参数；适配器改用
`DSH_PERMISSION_MODE` 环境变量（fix=`workspace-write`，explain/review=`read-only`），
兼容不支持该 flag 的版本。

如果凭证通过环境变量提供，还必须把它加入 `backend_env_allowlist`，否则平台的安全环境
清洗会移除它：

```yaml
agent_backend: claude-code
backend_env_allowlist: ["ANTHROPIC_API_KEY"]  # Claude；Codex 可用 CODEX_API_KEY
```

Codex 的额外限制：当前 Codex CLI 只接受 Responses API，`wire_api = "chat"` 已被移除；
DeepSeek 的 Chat Completions 端点不能直接作为 Codex provider。要使用 Codex，请使用
OpenAI/ChatGPT 登录，或接入一个真正兼容 Responses API 的代理。

Codex 默认读取 `CODEX_HOME/config.toml` 的模型。如果那里残留了 Cursor 等其它工具的
模型名（例如 `gpt-5.6-luna`），Codex 会报 `Unknown model` 并可能长时间重试。可以在
issue-fix-bot 配置里显式指定 Codex 支持的模型：

```yaml
agent_backend: codex
backend_model: gpt-5.1-codex  # 必须是你的 Codex 账号支持的模型
# 或让适配器读取本机 `codex debug models` 并选第一个 API 可见模型：
# backend_model: auto
```

`backend_model: auto` 只对 Codex 生效；它会执行 `codex debug models`，按 Codex
自带的 priority/visibility 选择一个合法模型，适合 `CODEX_HOME` 里残留了其它工具模型名
（例如 `gpt-5.6-luna`）的情况。该目录由本机 Codex 版本提供，因此比硬编码模型名更稳。

`backend_model` 也会作为 `--model` 传给 Claude Code / Cursor Agent；DeepSeek Harness
不传该参数。

Claude Code 的 `--bare` 模式不读取订阅 OAuth 登录；本适配器没有使用 `--bare`，所以
`CLAUDE_CODE_OAUTH_TOKEN` 可用。若你自定义了 `backend_args` 加入 `--bare`，需要改用
`ANTHROPIC_API_KEY` 或 `apiKeyHelper`。

## Codex 诊断（不打印密钥）

在登录 Codex 的机器上运行：

```bash
uv run python scripts/diagnose_local_codex.py
```

它会输出 `codex login status`、`codex doctor` 的认证/provider 信息、脱敏后的
`CODEX_HOME/config.toml`，以及 `codex debug models` 的可见模型列表；不会读取或打印
`auth.json`、API key、token。把输出发出来即可判断是 OpenAI key、自定义 provider 还是
账号登录。

## Magpie / 喜鹊本地网关

如果本机 Codex 的 `CODEX_HOME/config.toml` 包含类似：

```toml
model_provider = "magpie"
model = "trae-cn/deepseek-v4.1-flash-1214-max"
openai_base_url = "http://127.0.0.1:3425/backend-api/codex"

[model_providers.custom]
base_url = "http://127.0.0.1:3425/v1"
wire_api = "responses"
requires_openai_auth = true
```

说明 Codex 正在通过 Magpie（喜鹊）本地网关运行。**不要把 `auth.json` 里的 key 复制到项目**
；直接把项目切到 Codex 后端即可，Codex 会自己读取该网关和凭证：

`.env`（本地、已被 gitignore）建议：

```env
ISSUE_FIX_BOT_AGENT_BACKEND=codex
CODEX_HOME="C:\Users\<you>\.codex"
# 可选；留空则使用 Codex config.toml 的模型
# ISSUE_FIX_BOT_BACKEND_MODEL=trae-cn/deepseek-v4.1-flash-1214-max
```

平台的「设置 → 执行方式」也应显示 Codex；如果之前保存过 API 设置，确认数据库里的
`agent_backend` 也是 `codex`。`backend_model` 留空时使用 Codex `config.toml` 里的
模型；也可以显式设为 `trae-cn/deepseek-v4.1-flash-1214-max`。注意：

- Magpie 网关绑定 `127.0.0.1:3425`，所以 worker/CLI 必须运行在这台 Windows 主机上；
  Docker、WSL 或远程 worker 访问不到。
- 如果系统设置了 `HTTP_PROXY`/`HTTPS_PROXY`，Codex 可能把本地 Magpie 请求也发给代理，
  表现为反复 `Reconnecting` 或 502。设置 `ISSUE_FIX_BOT_BACKEND_CLEAR_PROXY=1`
  （或 `backend_clear_proxy: true`）让 CLI 后端清掉代理，仅保留 localhost 的 NO_PROXY。
- Magpie 的 `/v1` 是 Responses API 网关，不适合直接当项目 API Key 的 Chat Completions
  provider；走 Codex 后端是正确路径。
- 运行 `uv run issue-fix-bot runtime list` 应看到 `codex ready`；然后运行
  `uv run python scripts/test_local_cli_backend.py codex`（不传 `--model`，使用 Codex
  当前配置的 Magpie 模型）。

## 本机验收命令

在已经登录目标 CLI 的机器上（Windows 也可）运行：

```bash
uv run python scripts/test_local_cli_backend.py codex --model auto
uv run python scripts/test_local_cli_backend.py claude-code
uv run python scripts/test_local_cli_backend.py cursor-agent
uv run python scripts/test_local_cli_backend.py deepseek-harness --env-key DEEPSEEK_API_KEY
```

脚本会创建临时 Git 仓库，走正式 `run_agent` 路径，要求 CLI 创建 `hello.txt` 并生成
patch；`PASS` 才表示本机 CLI 链路可用。它不会修改你的项目仓库。

## 执行边界

- `fix` / `ci_fix` 允许改工作区；`explain` / `review` 使用只读权限模式，并在运行后检查
  `git status`，发现改动即失败。
- CLI 输出写入 `agent-log.json`；补丁仍走 `generate_patch`、路径策略和 artifact 校验，
  测试命令、Draft PR 流程与 API 模式一致。
- 提示词会明确要求不创建 commit、不 push、不访问仓库外路径。
- 设置页的“已安装/可用”只表示本机探测到可执行文件；CLI 是否已登录、模型是否
  可用仍由该工具自身的配置决定。
- 启动 CLI 时使用 `sanitized_env()`，名称含 `KEY` / `TOKEN` / `SECRET` 的环境变量不会
  默认传入；CLI 使用自己 `~/.claude`、`~/.codex` 等目录中的登录态。若某个 CLI 必须用
  环境变量认证，可在配置中显式列出 `backend_env_allowlist`（例如 DeepSeek Harness 的
  `DEEPSEEK_API_KEY`），只传这一项。
- **当前 CLI 模式没有 Docker 隔离**，只在可信的自托管机器上使用。Issue/PR 文本仍按不可信
  数据处理；不要把本机 CLI 指向不可信的 queue worker。
- CLI 模式通常没有 token/成本回报，任务详情会显示后端名称，成本记为 `$0`，不伪造金额。

## 已知限制与下一步

- 远程 Runtime Daemon（注册、心跳、领任务、流式日志）尚未实现；当前只复用平台进程所在机器。
- DeepSeek Harness 使用 `dsh --profile headless`；已验证本机 DeepSeek 凭证下的
  headless 调用和 patch 收集，但其它 profile/ACP 未验证。
- 不同 CLI 的权限模式、输出格式和错误码需要按版本维护契约测试。
- 使用个人订阅的 CLI 在服务器上批量运行前，请确认对应服务条款。
