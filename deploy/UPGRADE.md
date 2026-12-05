# 升级与数据库迁移（REL-024）

## 推荐流程

1. **备份**（必做）
2. 更新代码包 / 镜像
3. 安装依赖
4. 执行数据库迁移
5. 重启服务
6. 健康检查

```bash
APP_DIR=/opt/issue-fix-bot
cd "$APP_DIR"

# 1) 全量数据备份（平台库 + secrets + .env）
bash deploy/backup.sh

# 或仅备份 SQLite（迁移前）
.venv/bin/python -m issue_fix_bot db migrate --repo-root "$APP_DIR" --backup

# 2–3) 解压新包后
bash deploy/install.sh

# 4) 显式迁移（install/启动时也会幂等执行；升级窗口建议单独跑）
.venv/bin/python -m issue_fix_bot db migrate --repo-root "$APP_DIR" --backup
.venv/bin/python -m issue_fix_bot db status --repo-root "$APP_DIR"

# 5–6)
systemctl restart issue-fix-bot
curl -fsS http://127.0.0.1:8788/health
.venv/bin/python -m issue_fix_bot doctor --repo-root "$APP_DIR" --skip-redis
```

一键脚本（宝塔 / systemd）：

```bash
bash deploy/upgrade.sh
```

Compose：

```bash
bash deploy/backup.sh   # COMPOSE=1 bash deploy/backup.sh
docker compose build --pull
docker compose up -d
docker compose exec console python -m issue_fix_bot db migrate --repo-root /app --backup
docker compose exec console python -m issue_fix_bot db status --repo-root /app
curl -fsS http://127.0.0.1:8788/health
```

## 迁移机制

| 层级 | 说明 |
| --- | --- |
| `SCHEMA` + `PlatformDB._migrate` | 启动时幂等建表 / `ALTER`（兼容旧库） |
| `schema_migrations` | 记录已应用修订（`inline_schema_v1` + 命名迁移） |
| `platform_meta.schema_revision` | 当前 head 修订号，便于运维查看 |

CLI：

```bash
issue-fix-bot db status --repo-root .
issue-fix-bot db migrate --repo-root . --backup
```

新增破坏性变更时：在 `issue_fix_bot/platform/migrate.py` 的 `NAMED_MIGRATIONS` 追加函数，并更新 `HEAD_REVISION`。

## 回滚

1. 停服务：`systemctl stop issue-fix-bot`
2. 恢复数据（二选一）：
   - 全量归档：`bash deploy/restore.sh /opt/issue-fix-bot/backups/ifb-backup-….tgz`
   - 仅 SQLite：`issue-fix-bot db restore --repo-root /opt/issue-fix-bot --backup …/platform-….sqlite3`
3. 如有代码回退，解压上一版部署包后 `bash deploy/install.sh`
4. 启动并检查 `/health`、`db status`

> SQLite 不支持完整 down migration；以备份回滚为准。恢复前脚本会先打一份 safety 备份。

## 与首次启动的关系

新安装仍走 [INIT.md](./INIT.md)。本页只覆盖**已有数据**的版本升级。
