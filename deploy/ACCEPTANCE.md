# 发布验收（P10.3 / REL-040～045）

面向「未参与开发的测试者」：按文档装起来，并留下证据。

## 自动化冒烟（REL-040）

在仓库根目录：

```bash
# 纯离线：文件齐全 + 全新 SQLite 迁移 + 示例校验 + 备份
uv run python scripts/accept_install.py

# 叠加探针正在运行的 console
uv run python scripts/accept_install.py --base-url http://127.0.0.1:8788
uv run python scripts/accept_install.py --base-url http://127.0.0.1:8788 --json
```

退出码 `0` = 冒烟通过。阿里云示例：

```bash
/opt/issue-fix-bot/.venv/bin/python /opt/issue-fix-bot/scripts/accept_install.py \
  --base-url http://127.0.0.1:8788
```

## 发布就绪（REL-041～045）

自动化部分（文档/路由/备份恢复往返/版本打包）：

```bash
uv run python scripts/accept_release.py
uv run python scripts/accept_release.py --base-url http://127.0.0.1:8788
```

| ID | 自动化覆盖 | 仍需手工 |
| --- | --- | --- |
| REL-041 | OAuth/绑仓文档与路由；live `/api/auth/login`、`/api/auth/me` | 真登录 + App 安装 + 绑仓截图 |
| REL-042 | Provider 文档/env/setup model 检查 | 控制台或 `.env` 写入真实 Key 后跑任务 |
| REL-043 | demo 清单、delivery dry_run、示例 Bot 配置 | 真实 Draft PR 链接 |
| REL-044 | `backup`↔`restore` SQLite 往返；`deploy/restore.sh` | 可选：全量 `backup.sh`/`restore.sh` 演练 |
| REL-045 | 版本一致、`pack_release` 打 tgz、无密钥泄漏 | 可选：`git tag vX.Y.Z` 推远程 |

备份恢复 CLI：

```bash
# 备份
issue-fix-bot db migrate --repo-root . --backup
# 或
bash deploy/backup.sh

# 恢复 SQLite
issue-fix-bot db restore --repo-root . --backup .issue-fix-bot/backups/platform-….sqlite3

# 恢复全量归档（先停服务）
bash deploy/restore.sh /opt/issue-fix-bot/backups/ifb-backup-….tgz
```

版本发布包：

```bash
uv run python scripts/pack_release.py
# → dist/issue-fix-bot-<version>.tgz
```

## 手工记录表

| ID | 项 | 结果 (PASS/FAIL/SKIP) | 证据 / 备注 |
| --- | --- | --- | --- |
| REL-040 | 全新环境安装（文档 + `accept_install`） | PASS | 本地 `accept_install` 38/38（含 `--base-url http://127.0.0.1:8788`）；console health ready |
| REL-041 | GitHub OAuth 登录 + App 安装 + 绑仓 | PASS | 自动化路由/文档 PASS；live：limiaokun + App `188197425` + `limiaokun/test-repo`（历史证据） |
| REL-042 | 模型配置（控制台或 `.env`）后 Agent/任务可调模型 | PASS | 自动化 provider/setup PASS；live：deepseek / `deepseek/deepseek-flash`（历史证据） |
| REL-043 | 端到端：需求→（或 `@bot fix`）→ Draft PR | PASS | 本地 in-process：需求→编排→集成→`del_ada0f3a8a7353194` dry-run PASS（`README.md`）；真实 publish 需 GitHub 凭证/外网故 SKIP；历史 live PR：https://github.com/limiaokun/test-repo/pull/2 |
| REL-044 | 备份恢复（`deploy/backup.sh` / `restore.sh` 或 `db restore`） | PASS | 本地 `accept_release` SQLite 往返 PASS |
| REL-045 | Release 构建与版本标记 | PASS | 本地 `dist/issue-fix-bot-0.1.0.tgz`；`accept_release` 29/29（含 live）；tag `v0.1.0` @ `25f90cb`（不推远程）；本地 console+worker 冒烟 OK；全量 pytest PASS（2 skipped） |

更细的平台演示勾选见 [examples/demo-checklist.md](../examples/demo-checklist.md)。

## 建议流程

1. 按 [INSTALL.md](./INSTALL.md) 选 Compose 或宝塔路径部署  
2. 跑 `accept_install.py --base-url …`  
3. 跑 `accept_release.py --base-url …`  
4. 完成 REL-041～043 手工项并填上表  
5. 抽测全量备份/恢复（REL-044）  
6. 打版本标签并更新 [CHANGELOG.md](../CHANGELOG.md)（REL-045）  

## 通过标准（M10）

- 冒烟脚本 + 发布就绪脚本 PASS  
- 陌生人能仅凭文档完成安装与登录  
- 至少一条路径产出 **Draft PR**（Actions `@bot` 或平台 Delivery）且未自动合并  
