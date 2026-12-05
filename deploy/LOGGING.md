# 健康检查与日志采集（REL-025）

## 健康检查

| 路径 | 用途 |
| --- | --- |
| `GET /health` | 存活探针（轻量；degraded 仍 200） |
| `GET /health?deep=1` | 含 database / schema / oauth / admin 明细 |
| `GET /ready` | 就绪探针（`not_ready` 时 **503**） |

```bash
curl -fsS http://127.0.0.1:8788/health
curl -fsS http://127.0.0.1:8788/health?deep=1
curl -fsS http://127.0.0.1:8788/ready
```

宝塔 / Nginx 探活建议用 `/health`；编排就绪用 `/ready`。

Compose 镜像 `HEALTHCHECK` 继续打 `/health`。

## 日志

进程启动时（`console serve` / `queue worker`）自动配置：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `ISSUE_FIX_BOT_LOG_LEVEL` | `INFO` | DEBUG / INFO / WARNING / ERROR |
| `ISSUE_FIX_BOT_LOG_JSON` | `1` | JSON 行日志；设 `0` 为文本 |
| `ISSUE_FIX_BOT_LOG_FILE` | `.issue-fix-bot/logs/issue-fix-bot.log` | 文件落盘；同时写 stderr |

每条日志带 `correlation_id`（有平台请求时来自 `X-Correlation-ID` / OBS）。

### systemd / 宝塔

```bash
journalctl -u issue-fix-bot -f
journalctl -u issue-fix-bot --since "1 hour ago"
tail -f /opt/issue-fix-bot/.issue-fix-bot/logs/issue-fix-bot.log
```

备份脚本已包含 `.issue-fix-bot/`，日志会随全量备份带走；大日志可定期 `truncate` 或外挂 logrotate。

### Compose

```bash
docker compose logs -f console worker
docker compose exec console tail -n 200 /app/.issue-fix-bot/logs/issue-fix-bot.log
```

## 与审计的关系

- **运行日志**：本页（stderr / 文件 / journal）
- **业务审计**：控制台「审计」+ `/api/audit-logs` + correlation `/api/traces/:id`
