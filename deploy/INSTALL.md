# 安装部署指南（REL-031）

面向**未参与开发**的自托管用户。选一条路径即可。

## 路径对比

| 路径 | 适合 | 内存 | 文档 |
| --- | --- | --- | --- |
| **A. Docker Compose** | 想一键拉起 console + worker + redis | ≥4G 更稳 | [COMPOSE.md](./COMPOSE.md) |
| **B. 宝塔 / systemd** | 2G 小机、已有 Nginx | 2G 可跑 console | [README.md](./README.md) |
| **C. 仅 GitHub Actions** | 不跑平台控制台，只用 `@bot` | 0（跑在 Actions） | 根 [README.md](../README.md) |

共用后续步骤：[INIT.md](./INIT.md)（首次登录）→ [GITHUB_APP_SETUP](../docs/GITHUB_APP_SETUP.md) → [PROVIDER_SETUP](../docs/PROVIDER_SETUP.md)。  
许可证：[../LICENSE](../LICENSE)（PolyForm NC）· 商业：[../COMMERCIAL.md](../COMMERCIAL.md) · 安全：[../SECURITY.md](../SECURITY.md)。

---

## A. Docker Compose

```bash
git clone <本仓库> && cd <repo>
cp deploy/compose.env.example .env
# 编辑：SESSION_SECRET、OAuth、PUBLIC_BASE_URL、模型 Key
mkdir -p secrets
bash deploy/compose-up.sh
curl -fsS http://127.0.0.1:8788/health
curl -fsS http://127.0.0.1:8788/ready
```

升级：见 [UPGRADE.md](./UPGRADE.md)。日志：见 [LOGGING.md](./LOGGING.md)。

---

## B. 宝塔 / systemd（推荐小机）

### 1. 打包（开发机）

```powershell
.\deploy\pack.ps1
# → deploy/issue-fix-bot-deploy.tgz
```

### 2. 上传安装

```bash
scp deploy/issue-fix-bot-deploy.tgz root@YOUR_HOST:/tmp/
ssh root@YOUR_HOST
mkdir -p /opt/issue-fix-bot
tar -xzf /tmp/issue-fix-bot-deploy.tgz -C /opt/issue-fix-bot
bash /opt/issue-fix-bot/deploy/install.sh
cp /opt/issue-fix-bot/deploy/env.production.example /opt/issue-fix-bot/.env
nano /opt/issue-fix-bot/.env
```

必填：`ISSUE_FIX_BOT_PUBLIC_BASE_URL`、`SESSION_SECRET`、OAuth Client ID/Secret。

### 3. 自检与启动

```bash
/opt/issue-fix-bot/.venv/bin/python -m issue_fix_bot doctor --repo-root /opt/issue-fix-bot
systemctl restart issue-fix-bot
curl -fsS http://127.0.0.1:8788/health
curl -fsS http://127.0.0.1:8788/api/setup/status
```

### 4. Nginx / 宝塔

1. 添加站点（域名或 IP）
2. 配置换成 `deploy/nginx.site.conf`
3. 有域名则申请 SSL
4. **不要**对公网开放 8788

一键升级：`bash /opt/issue-fix-bot/deploy/upgrade.sh`（含备份）。

---

## C. 仅 Actions 机器人

不部署平台时：

1. 复制 `issue_fix_bot/`、`pyproject.toml`、`uv.lock`、`.github/workflows/`、`.github/actions/` 到目标仓
2. Secrets 填 `DEEPSEEK_API_KEY`（及可选 App 凭证）
3. 添加 `.github/issue-fix-bot.yml`
4. Issue 评论 `@bot fix this`

详见根 README「GitHub Actions」一节。

---

演示勾选与示例配置见 [examples/README.md](../examples/README.md)。  
发布验收冒烟见 [ACCEPTANCE.md](./ACCEPTANCE.md)（`scripts/accept_install.py`）。

## 验收清单

- [ ] `curl /health` → `ok: true`
- [ ] `issue-fix-bot doctor` 无 error 级项
- [ ] 浏览器能打开登录页；OAuth 回调成功
- [ ] 首个账号成为管理员（INIT）
- [ ] 安装 GitHub App 并绑定至少一个仓库
- [ ] 控制台或 `.env` 配置模型 Key
- [ ] （可选）触发一次 `@bot explain` 或平台任务

失败时优先看：`journalctl -u issue-fix-bot -n 100` 与 `.issue-fix-bot/logs/issue-fix-bot.log`。
