# Demo 与示例配置（REL-038）

本目录提供**可复制的示例**，不含真实密钥。完整安装见 [deploy/INSTALL.md](../deploy/INSTALL.md)。

## 目录

| 路径 | 用途 |
| --- | --- |
| [bot-config/issue-fix-bot.yml](./bot-config/issue-fix-bot.yml) | 目标仓库 Bot 配置模板 |
| [fleet/issue-fix-bot.fleet.yml](./fleet/issue-fix-bot.fleet.yml) | 多仓 fleet 示例（文件队列） |
| [skills/hello-review.md](./skills/hello-review.md) | 可粘贴到控制台的 Skill 正文 |
| [workflow/minimal-schema.json](./workflow/minimal-schema.json) | 最小工作流 schema 参考 |
| [demo-checklist.md](./demo-checklist.md) | 端到端演示勾选清单 |

已有示例（仓库其他位置）：

- `.env.example` / `deploy/compose.env.example` / `deploy/env.production.example`
- `.github/issue-fix-bot.fleet.example.yml`
- `.github/issue-fix-bot.controlplane.example.yml`
- `deploy/compose.fleet.yml`

---

## Demo A：仅 GitHub Actions（15 分钟）

1. 新建空仓库 `demo-ifb`（或 fork 本仓的精简拷贝）。  
2. 复制 `issue_fix_bot/`、`pyproject.toml`、`uv.lock`、`.github/workflows/`、`.github/actions/`。  
3. 复制 [bot-config/issue-fix-bot.yml](./bot-config/issue-fix-bot.yml) → 目标仓 `.github/issue-fix-bot.yml`，按需改 `allowed_paths` / `test_command`。  
4. Secrets：`DEEPSEEK_API_KEY`（可选 App 凭证，见 [GITHUB_APP_SETUP](../docs/GITHUB_APP_SETUP.md)）。  
5. 开 Issue：`Add a ping CLI subcommand` → 评论 `@bot fix this`。  
6. 验收：Actions 成功 + Draft PR 出现。  

也可先试只读：`@bot explain`。

---

## Demo B：自托管平台 + 绑仓

1. `cp deploy/compose.env.example .env` 并填写 OAuth / SESSION_SECRET / 模型 Key。  
2. `bash deploy/compose-up.sh` → `curl /health`。  
3. 浏览器登录（首个账号=管理员）→ 装 GitHub App → 绑 `demo-ifb`。  
4. 控制台 Skills：粘贴 [skills/hello-review.md](./skills/hello-review.md) → publish → grant 给 reviewer 模板。  
5. 低风险需求走一遍：Context 扫描 → Plan → Orchestration → 工作流「从编排生成」→ start/advance。  
6. Integrations 质量检查 → Delivery publish（可先 dry-run）。  

细节勾选：[demo-checklist.md](./demo-checklist.md)。

---

## 安全提醒

- 示例中的 `owner/example-repo` 请改成你的仓库全名。  
- 勿把填过密钥的 `.env` 提交进 git。  
- Compose 默认不挂 Docker Socket；真沙箱风险见 `deploy/COMPOSE.md`。  
