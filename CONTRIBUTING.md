# 贡献指南（REL-036）

感谢关注 Issue Fix Bot。提交代码前请阅读 `LICENSE`（PolyForm Noncommercial 1.0.0）与本文件。

## 开发环境

```bash
uv sync --all-extras --dev
cp .env.example .env   # 本地可只填模型 Key
uv run ruff check .
uv run pytest
```

平台相关改动可再跑：

```bash
uv run issue-fix-bot doctor --repo-root . --skip-redis
```

前端：

```bash
cd frontend && npm ci && npm run build
```

## 分支与 PR

1. Fork / 建分支：`feat/...`、`fix/...`、`docs/...`  
2. 保持改动聚焦；不要顺手大重构无关文件  
3. 打开 PR，按模板填写目的、测试与风险  
4. 通过维护者审查后合并  

Commit 建议：简短说明「为什么」，可用 `feat:` / `fix:` / `docs:` 前缀。

## 代码约定

- Python 3.11+；格式与静态检查用 **ruff**  
- 平台 DB 变更：优先幂等 `_migrate` + `issue_fix_bot/platform/migrate.py` 命名修订，并更新 `deploy/UPGRADE.md`  
- 安全相关（沙箱、凭证、路径策略、Webhook 签名）改动请在 PR 中单独标明  
- 不要提交真实密钥、`.env`、私钥、个人数据  

## Issue

- Bug：复现步骤、期望/实际、版本或 commit、日志脱敏摘要  
- 功能：场景与非目标；避免一次性超大需求  
- 安全漏洞：**不要**开公开 Issue，见 [SECURITY.md](./SECURITY.md)  

## 许可证与商业

贡献默认在仓库许可证下提供。商业使用见 [COMMERCIAL.md](./COMMERCIAL.md)。
