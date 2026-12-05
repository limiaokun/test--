# 首次启动与管理员初始化（REL-021 / REL-022）

## 一句话

填好 `.env` → `issue-fix-bot doctor` → 启动 console → 用 GitHub OAuth 登录，**第一个成功登录的账号成为管理员（owner）**。

## 1. 准备环境变量

复制示例并填写：

```bash
# 宝塔 / systemd
cp deploy/env.production.example .env

# Docker Compose
cp deploy/compose.env.example .env
```

必填：

| 变量 | 说明 |
| --- | --- |
| `ISSUE_FIX_BOT_PUBLIC_BASE_URL` | 浏览器访问的公网/本机地址 |
| `ISSUE_FIX_BOT_SESSION_SECRET` | 长随机串（勿用示例占位值） |
| `ISSUE_FIX_BOT_OAUTH_CLIENT_ID` / `SECRET` | GitHub OAuth App |

可选：

| 变量 | 说明 |
| --- | --- |
| `ISSUE_FIX_BOT_BOOTSTRAP_ADMIN_LOGINS` | 逗号分隔 GitHub login；限制**谁**能成为首个管理员 |
| `ISSUE_FIX_BOT_ALLOW_SIGNUPS` | 默认 `1`；设为 `0` 后拒绝新用户建租户 |
| `ISSUE_FIX_BOT_REDIS_URL` | Compose / 多 worker 时需要 |
| `ISSUE_FIX_BOT_APP_ID` + `PRIVATE_KEY_FILE` | GitHub App（可登录后再装） |

## 2. 自检

```bash
# 仓库根目录
.venv/bin/python -m issue_fix_bot doctor --repo-root .
# 或
uv run issue-fix-bot doctor
```

退出码：`0`=就绪，`2`=有阻塞项（error 级）。

HTTP：

```bash
curl -sS http://127.0.0.1:8788/api/setup/status
curl -sS http://127.0.0.1:8788/health
```

`/health` 含 `setup_ready` / `admin_initialized`；详细检查项见 `/api/setup/status`。

## 3. 管理员初始化

1. 打开控制台登录页，点「使用 GitHub 登录」。
2. 若配置了 `BOOTSTRAP_ADMIN_LOGINS`，仅名单内账号可通过。
3. 首个用户自动获得个人 workspace + `owner` 角色；审计动作 `setup.bootstrap_admin`。
4. 随后走引导：安装 GitHub App → 绑仓 → 模型 Key。

初始化完成后建议：

```bash
# 可选：关闭开放注册
ISSUE_FIX_BOT_ALLOW_SIGNUPS=0
systemctl restart issue-fix-bot   # 或 docker compose up -d
```

## 4. 本地 queue worker（可选）

平台编排入队后，若仪表盘显示「Worker 无心跳」、任务一直 `QUEUED`，需要本机 worker：

```bash
systemctl enable --now issue-fix-bot-worker
# 或重装时：INSTALL_WORKER=1 bash deploy/install.sh
```

2G 宝塔机默认仍可只跑 console，Agent 走 GitHub Actions；worker 单元限制 `MemoryMax=768M`。

## 5. 与 Compose / 宝塔的关系

- Compose：见 [COMPOSE.md](./COMPOSE.md)
- 宝塔单机：见 [README.md](./README.md)
