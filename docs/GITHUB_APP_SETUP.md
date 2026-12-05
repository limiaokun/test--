# GitHub App 与 OAuth 配置（REL-032）

自托管平台需要两类 GitHub 集成：

| 用途 | 类型 | 作用 |
| --- | --- | --- |
| 登录控制台 | **OAuth App** | 识别操作员身份、建 Session |
| 仓库权限 / Webhook / 发 PR | **GitHub App** | Installation token、绑仓、可选中央调度 |

> OAuth **不能**替代 App：登录 ≠ 仓库写权限。

回调与主页 URL 必须与 `ISSUE_FIX_BOT_PUBLIC_BASE_URL` 一致（公网建议 HTTPS）。

---

## 1. OAuth App（登录）

1. GitHub → Settings → Developer settings → **OAuth Apps** → New
2. Application name：任意（如 `Issue Fix Bot Console`）
3. Homepage URL：`https://YOUR_DOMAIN/`
4. Authorization callback URL：`https://YOUR_DOMAIN/api/auth/callback`
5. 创建后复制 **Client ID**，生成 **Client Secret**

写入 `.env`：

```bash
ISSUE_FIX_BOT_OAUTH_CLIENT_ID=...
ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET=...
ISSUE_FIX_BOT_OAUTH_REDIRECT_URI=https://YOUR_DOMAIN/api/auth/callback
ISSUE_FIX_BOT_PUBLIC_BASE_URL=https://YOUR_DOMAIN
```

本地开发可用 `http://127.0.0.1:8788`（GitHub 允许 localhost 回调）。

可选限制首个管理员：

```bash
ISSUE_FIX_BOT_BOOTSTRAP_ADMIN_LOGINS=your-github-login
```

---

## 2. GitHub App（仓库与执行）

### 2.1 创建 App

1. GitHub → Settings → Developer settings → **GitHub Apps** → New
2. 填写：
   - GitHub App name → 记下 **slug**（安装 URL 用）
   - Homepage URL：与平台相同
   - Callback URL（可选）：`https://YOUR_DOMAIN/api/github/installation/callback`
   - Webhook：若用中央调度，填 `https://YOUR_DOMAIN/webhook`（或 controlplane 的 `/t/<tenant>/webhook`）并设 Secret；仅用 Actions 触发可先不启用 Webhook
3. Repository permissions（建议最小集）：
   - **Contents**：Read & write
   - **Issues**：Read & write
   - **Pull requests**：Read & write
   - **Actions**：Read（CI 修复拉日志）
   - **Metadata**：Read
4. 订阅事件（若开 Webhook）：`Issue comment`、`Ping`；CI 修复另需 `Workflow run`（看你是否用 webhook 路径）
5. Where can this App be installed：Only on this account / Any（按需要）
6. 创建后：记下 **App ID**，生成并下载 **Private Key**（`.pem`）

### 2.2 部署到自托管机

```bash
mkdir -p /opt/issue-fix-bot/secrets
# 上传 pem，权限收紧
chmod 600 /opt/issue-fix-bot/secrets/github-app.pem
chown www:www /opt/issue-fix-bot/secrets/github-app.pem   # 按实际运行用户
```

`.env`：

```bash
ISSUE_FIX_BOT_APP_ID=123456
ISSUE_FIX_BOT_APP_SLUG=your-app-slug
ISSUE_FIX_BOT_APP_PRIVATE_KEY_FILE=/opt/issue-fix-bot/secrets/github-app.pem
# 可选 Webhook
ISSUE_FIX_BOT_WEBHOOK_SECRET=...
```

Compose 默认挂载 `./secrets` → `/app/secrets`，密钥路径用 `/app/secrets/github-app.pem`。

也可把 PEM 全文放进环境变量 `ISSUE_FIX_BOT_APP_PRIVATE_KEY`（多行或 `\n`）。

### 2.3 安装到仓库

1. 打开控制台引导页「连接 App」，或访问  
   `https://github.com/apps/<APP_SLUG>/installations/new`
2. 选择要授权的仓库 → Install
3. 回到平台 → 绑定仓库

未配置 `APP_SLUG` 时，引导页无法自动生成安装链接，需手动打开上述 URL。

---

## 3. 仅 Actions（无平台）时的 App

在目标仓库 Secrets：

- `ISSUE_FIX_BOT_APP_ID`
- `ISSUE_FIX_BOT_APP_PRIVATE_KEY`
- （可选）`ISSUE_FIX_BOT_APP_INSTALLATION_ID`

未配置时继续用 `GITHUB_TOKEN`。详见根 README「GitHub App」一节。

---

## 4. 校验

```bash
# 平台
curl -fsS http://127.0.0.1:8788/api/setup/status
# doctor 中 oauth / github_app 项应为 OK 或可接受的 warning

# App API（需本机已导出凭证）
uv run issue-fix-bot repos list
```

登录失败常见原因：回调 URL 与 `PUBLIC_BASE_URL` 不一致、HTTP/HTTPS 混用、Client Secret 拷错。

App 安装后仍无法绑仓：检查 private key 路径/权限、App 是否装到了正确账号、Contents/Metadata 权限是否勾选。
