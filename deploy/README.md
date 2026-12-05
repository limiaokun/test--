# 轻量服务器部署（宝塔 / 阿里云）

> **总览请先读 [INSTALL.md](./INSTALL.md)**（REL-031）。本页是 2G 宝塔路径的速查。

目标机示例：2 核 2G、公网 IP、已装宝塔。

> Compose：[COMPOSE.md](./COMPOSE.md) · 首次启动：[INIT.md](./INIT.md) · 升级：[UPGRADE.md](./UPGRADE.md) · 日志：[LOGGING.md](./LOGGING.md) · 验收：[ACCEPTANCE.md](./ACCEPTANCE.md)  
> App/OAuth：[../docs/GITHUB_APP_SETUP.md](../docs/GITHUB_APP_SETUP.md) · 模型：[../docs/PROVIDER_SETUP.md](../docs/PROVIDER_SETUP.md)

## 架构（省内存）

- 本机默认只跑 **console**（`127.0.0.1:8788`）
- 宝塔 Nginx 反代 80/443 → 8788
- Agent 执行优先继续走 **GitHub Actions**（不在 2G 机器上跑 Docker 沙箱）
- 可选再开 **本地 queue worker**（`issue-fix-bot-worker.service`）消费平台入队任务；2G 机建议 `MemoryMax=768M`
- 可选再开 webhook（8787）
- 需要 Redis / 多 worker 时改用 Compose

## 本机打包

```powershell
.\deploy\pack.ps1
# 生成 deploy\issue-fix-bot-deploy.tgz
```

## 上传并安装（需 SSH）

```bash
scp deploy/issue-fix-bot-deploy.tgz root@47.93.99.110:/tmp/
ssh root@47.93.99.110
mkdir -p /opt/issue-fix-bot
tar -xzf /tmp/issue-fix-bot-deploy.tgz -C /opt/issue-fix-bot
bash /opt/issue-fix-bot/deploy/install.sh
nano /opt/issue-fix-bot/.env
# 自检环境变量与首次启动状态
/opt/issue-fix-bot/.venv/bin/python -m issue_fix_bot doctor --repo-root /opt/issue-fix-bot
systemctl restart issue-fix-bot
# 可选：本地消费平台队列（仪表盘「Worker 无心跳」时需要）
systemctl enable --now issue-fix-bot-worker
curl -sS http://127.0.0.1:8788/health
curl -sS http://127.0.0.1:8788/api/setup/status
```

浏览器打开站点 → GitHub 登录 → **首个账号成为管理员**（可选用 `ISSUE_FIX_BOT_BOOTSTRAP_ADMIN_LOGINS` 限制）。

## 宝塔

1. 网站 → 添加站点（域名或先用 IP）
2. 配置文件替换为 `deploy/nginx.site.conf` 内容
3. 申请 SSL（有域名时）
4. 防火墙放行 80/443；**不要**对公网开放 8788

## GitHub OAuth

`ISSUE_FIX_BOT_PUBLIC_BASE_URL` 与 Callback 必须是公网 HTTPS（或临时 HTTP+IP，但 OAuth 更推荐域名+HTTPS）。
