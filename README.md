# Issue Fix Bot

一个面向单仓库场景的 GitHub Issue 自动修复 MVP：维护者在 Issue 下评论 `@bot fix this`，机器人读取 Issue、修改代码、运行测试，并创建 Draft PR 供人工审查。

## 核心流程

1. `prepare`：校验触发命令和维护者写权限，读取 Issue 与仓库配置，生成运行上下文。
2. `agent`：在只读 GitHub 权限的独立作业中运行 `mini-swe-agent`，生成补丁并执行测试。
3. `publish`：在具有写权限的独立作业中校验补丁、推送分支并创建 Draft PR。

Agent 作业不接收 GitHub 写令牌，checkout 不持久化凭据，Shell 命令会移除名称包含 `KEY`、`TOKEN`、`SECRET`、`PASSWORD`、`CREDENTIAL` 的环境变量。

## 本地开发

要求 Python 3.11+ 和 uv。

```bash
uv sync --all-extras --dev
cp .env.example .env
# 在 .env 中填写 DEEPSEEK_API_KEY
uv run issue-fix-bot --help
uv run ruff check .
uv run pytest
```

默认模型为 `deepseek/deepseek-flash`。DeepSeek 官方 API 使用 `deepseek-flash` 别名，当前映射到 DeepSeek-V4.1-Flash-1017；LiteLLM 需要 provider 前缀。本地 `.env` 会覆盖同名环境变量，GitHub Actions 中仍从 Secrets 注入密钥。

## 仓库配置

在目标仓库根目录创建 `.github/issue-fix-bot.yml`：

```yaml
model: deepseek/deepseek-flash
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
max_patch_bytes: 2000000
```

## GitHub Actions

1. 将本项目的 `issue_fix_bot/`、`pyproject.toml`、`uv.lock`、`README.md` 和 `.github/workflows/` 复制到目标仓库。
2. 在仓库 Secrets 中添加 `DEEPSEEK_API_KEY`。
3. 确认仓库允许运行 GitHub Actions。
4. 维护者在 Issue 中评论 `@bot fix this`。

工作流使用三个权限隔离的作业。发布作业使用 `GITHUB_TOKEN` 推送 `bot/issue-<编号>` 分支并创建 Draft PR，不会自动合并。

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
- `agent-log.json`：脱敏后的 Agent 轨迹

补丁生成时会自动排除 `__pycache__`、`.pytest_cache`、`.ruff_cache`、构建产物和本地运行目录，避免测试产生的文件进入 PR。

本地运行时建议把 `.issue-fix-bot/` 加入目标仓库的 `.gitignore`，或把 `--output-dir` 指向仓库外的目录。

## 安全边界

- Issue 标题、正文和评论都视为不可信数据，不能覆盖系统指令。
- 禁止修改工作流、Git 元数据、环境文件和机器人配置。
- 补丁在发布作业中会再次校验路径策略。
- 测试失败时不会创建 PR。
- 本地 `LocalEnvironment` 不是严格沙箱。只应在一次性目录、容器或临时 CI runner 中运行，不要指向不可信的自托管 runner。

## 不做

- 自动合并或部署
- 多仓库管理
- Web UI、用户系统、任务队列
- 多 Agent 协作
- Kubernetes 和生产监控

详细范围见 [MVP_SCOPE.md](MVP_SCOPE.md)。
