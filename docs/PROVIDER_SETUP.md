# 模型 Provider 配置（REL-033）

Issue Fix Bot 通过 **LiteLLM** 调用模型。费用由你自己的 API Key 结算；项目不代管账单。

## 配置优先级

1. **控制台**「设置 / 引导」写入的租户 `provider_configs`（平台模式推荐）
2. 进程环境变量 / `.env`（Actions、本地 CLI、未登录前的默认）
3. 仓库 `.github/issue-fix-bot.yml` 的 `model` / `fallback_models` / `mode_models`

## 环境变量（DeepSeek 示例）

```bash
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_API_BASE=https://api.deepseek.com
ISSUE_FIX_BOT_MODEL=deepseek/deepseek-flash
```

LiteLLM 需要 `provider/model` 形式。`deepseek-flash` 为官方别名，映射到当前 Flash 型号。

### 其他常见 Provider

| Provider | 环境变量示例 | 模型名示例 |
| --- | --- | --- |
| OpenAI | `OPENAI_API_KEY` | `openai/gpt-4o-mini` |
| Anthropic | `ANTHROPIC_API_KEY` | `anthropic/claude-3-5-sonnet-latest` |
| Azure OpenAI | `AZURE_API_KEY` + base/version | `azure/<deployment>` |

具体以 LiteLLM 文档为准；控制台表单字段为 `provider` / `api_key` / `api_base` / `model`。

## 控制台配置

1. 登录平台 → 引导最后一步「模型配置」，或侧边「设置」
2. 填写 Provider、API Key、可选 Base URL、默认模型
3. 保存后，该租户入队的平台任务优先用此配置

密钥加密存储依赖 `ISSUE_FIX_BOT_SESSION_SECRET` / `config_secret`，部署后勿随意更换除非能接受重配 Key。

## 仓库级模型策略

`.github/issue-fix-bot.yml`：

```yaml
model: deepseek/deepseek-flash
fallback_models:
  - deepseek/deepseek-chat
mode_models:
  explain: deepseek/deepseek-flash
  review: deepseek/deepseek-flash
cost_limit: 3.0
daily_cost_limit: 10.0
```

- `fallback_models`：限流 / 超时 / 连接失败时切换
- `cost_limit` / `daily_cost_limit`：单次与近 24h 上限
- 平台还有租户日预算硬停（COST），与仓库限额叠加时以更严为准

## 无 Key 时的行为

- Compose 默认可设 `ISSUE_FIX_BOT_SANDBOX_COLLECT_ONLY=1`：worker 只跑产物收集路径，便于无模型时验通 EXE-022
- 真实修复 / 解释需要有效 Key，否则 Agent 步骤失败并回写原因

## 校验

```bash
# 环境里已有 Key 时
uv run issue-fix-bot doctor --repo-root .
# doctor 中 model 项应为「检测到模型 API Key」或提示去控制台配置

curl -fsS http://127.0.0.1:8788/health?deep=1
```

切勿把真实 Key 提交进 git；示例文件仅含空占位。
