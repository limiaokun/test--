# Docker Compose 自托管（P10 / REL-020）

面向单机或小团队自托管。V1 数据层仍是 **SQLite**（平台库）+ **Redis**（调度队列）。PostgreSQL 留到后续迁移。

## 拓扑

| 服务 | 作用 |
| --- | --- |
| `console` | 平台 API + SPA（8788） |
| `worker` | 队列消费 / 本地 sandbox 执行 |
| `redis` | `queue_backend=redis` |

**未包含：** `sandbox-manager` 挂载 Docker Socket、Postgres。见下文风险说明。

## 快速启动

```bash
cp deploy/compose.env.example .env
# 编辑 .env：SESSION_SECRET / OAuth / 模型 Key
mkdir -p secrets   # 可选放入 github-app.pem
docker compose up -d --build
curl -fsS http://127.0.0.1:8788/health
```

打开 http://127.0.0.1:8788/ 。首次登录见 [INIT.md](./INIT.md)；升级迁移见 [UPGRADE.md](./UPGRADE.md)。

```bash
docker compose exec console python -m issue_fix_bot doctor --repo-root /app
curl -fsS http://127.0.0.1:8788/api/setup/status
```

常用：

```bash
docker compose logs -f console worker
docker compose ps
docker compose down
```

## 环境变量

见 `deploy/compose.env.example`。Compose 会读取仓库根目录 `.env`。

关键项：

- `ISSUE_FIX_BOT_PUBLIC_BASE_URL` / OAuth 回调必须与浏览器访问地址一致
- `ISSUE_FIX_BOT_REDIS_URL` 在 compose 内默认 `redis://redis:6379/0`
- `ISSUE_FIX_BOT_SANDBOX_COLLECT_ONLY=1`：无模型 Key 时 worker 走产物收集路径（可验证 EXE-022）

Fleet 覆盖：`deploy/compose.fleet.yml`（已挂载为 `.github/issue-fix-bot.fleet.yml`）。

## 数据与备份（REL-023）

- 平台库：Docker volume `ifb_data` → `/app/.issue-fix-bot`
- Redis：`redis_data`
- 密钥：宿主机 `./secrets` 只读挂载

备份示例：

```bash
# 卷备份
COMPOSE=1 bash deploy/backup.sh

# 或直接
docker run --rm -v "$(basename "$PWD")_ifb_data":/data -v "$PWD/backups":/out alpine \
  tar -czf /out/ifb-data.tgz -C /data .
```

## 健康检查（REL-025）

- 镜像 / `console` 服务：`GET /health`（轻量）、`GET /ready`（就绪，失败 503）、`GET /health?deep=1`
- Redis：`redis-cli ping`
- Compose `healthcheck` 已配置；`docker compose ps` 应显示 healthy
- 日志：见 [LOGGING.md](./LOGGING.md)

## Sandbox 权限与风险（REL-026）

1. **默认不向任何服务挂载 `/var/run/docker.sock`。** Agent 容器若拿到宿主机 Docker Socket，即可逃逸到宿主机。
2. Compose worker 默认 `sandbox: local` + 可选 collect-only；真 Docker 沙箱应在独立、权限收紧的 Sandbox Manager 中实现，而不是给 `console`/`worker` 挂 socket。
3. 若你自行扩展 compose 增加 sandbox 服务：
   - 使用非特权用户、只读根、cap-drop、network none
   - 禁止 privileged / host PID/network
   - 凭证短时注入，不写进镜像层
4. 生产环境建议：Nginx/宝塔终止 TLS，仅反代 8788；不要把 Redis 端口暴露到公网。

## 与宝塔单机部署的关系

`deploy/README.md` 的 systemd 路径仍适用于 2G 小机。Compose 适合希望一键拉起 **console + worker + redis** 的环境；两者共享同一套 `.env` 语义。
