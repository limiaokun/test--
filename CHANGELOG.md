# Changelog

本文件记录面向使用者的显著变更。格式参考 [Keep a Changelog](https://keepachangelog.com/)，版本号遵循项目 `pyproject.toml`。

## [Unreleased]

### Added

- Multica 风格控制台：左侧图标导航 + 上下文侧栏 + 白色内容卡片  
- 任务看板（排队中 / 处理中 / 已完成 / 需要处理）与列表视图、仓库筛选  
- 三栏任务详情：主区结果/活动/产物 + 右侧属性面板  
- 智能体团队页、智能体详情页、用量页、收件箱页  
- 设计说明：`docs/design-plans/multica-style-console.md`
- 控制台后端聚合接口 `GET /api/console/bootstrap`（overview/tasks/repositories/model settings）
- 执行记录接口支持 `limit` 与 `template_id`；仓库接口返回任务数、进行中数与最近任务时间
- 本机 CLI Agent 后端：探测并调用 `claude-code` / `codex` / `cursor-agent`，`deepseek-harness` 先做检测
- `issue-fix-bot runtime list`、设置页「执行方式」选择、任务详情展示执行后端
- DeepSeek Harness `dsh --profile headless` 可执行；新增 `backend_env_allowlist` 显式传递 CLI 凭证
- Runtime 探测增加 CLI 登录状态（`ready` / `no-login` / `missing`），设置页不再把未登录的 CLI 显示为可用
- Codex `backend_model: auto` 会读取本机 `codex debug models` 目录并自动选择合法模型
- 新增 `scripts/test_local_cli_backend.py`，在已登录 CLI 的机器上一键验收本机执行链路
- 新增 `scripts/diagnose_local_codex.py`，输出脱敏的 Codex 认证/provider/模型诊断
- 支持 `ISSUE_FIX_BOT_BACKEND_MODEL` 环境变量；本地 Magpie/Codex 配置可直接落在 `.env`
- 本地 CLI 后端可清除继承的代理环境，修复 Magpie 本地网关被代理转发成 502 的问题
- 文档：`docs/LOCAL_RUNTIMES.md`（配置、权限边界与已知限制）

### Changed

- 控制台中性色、字体、圆角与间距对齐 Multica 的工作区视觉规范  
- 平台数据在布局层统一聚合（WorkspaceProvider），侧栏与页面共享任务/仓库/成本状态

### Fixed

- 本机 CLI 提示词改走 stdin，修复 Windows `.cmd` 参数注入风险与命令行长度限制
- `backend_command` 可覆盖 PATH 检测；Codex 默认参数适配当前 `--sandbox` 版本
- 选择 CLI 后端时不再因缺少 API Key 被降级为 collect-only
- 设置页默认只展示执行方式与当前状态，CLI 检测明细收进高级参数

## [0.1.0] - 2026-12-05

### Added

- 初始公开整理版本：GitHub Actions `@bot fix/explain/review`、CI 修复、fleet/queue/console MVP  
- 自托管平台能力：OAuth 登录、Project/Requirement/Context/Plan、Agent Registry、Orchestrator、Sandbox/Integration、Quality、Workflow、Skills  
- Runtime Adapter 与本地 sandbox 执行路径（EXE-020～024）  
- 沙箱权限注入（命令/文件/网络，EXE-023）与取消/超时/容器回收（EXE-025）  
- Patch / Commit 产物校验：`artifact_validate`、`patch-validation.json`（EXE-026）  
- 可观测性 correlation / 审计查询；成本台账与日预算硬停  
- Docker Compose 拓扑（REL-020）、首次启动与 doctor（REL-021/022）、备份（REL-023）、迁移账本（REL-024）、健康检查与日志（REL-025）  
- 文档：`deploy/INSTALL.md`、`INIT`/`UPGRADE`/`LOGGING`、`docs/GITHUB_APP_SETUP.md`、`docs/PROVIDER_SETUP.md`、`docs/SKILLS_GUIDE.md`、`docs/WORKFLOW_GUIDE.md`  
- 示例包：`examples/`（Bot/fleet 配置、Skill、Workflow schema、演示清单）  
- 发布验收：`scripts/accept_install.py`、`deploy/ACCEPTANCE.md`（REL-040）  
- 发布就绪：`scripts/accept_release.py`、`deploy/restore.sh`、`db restore`、`scripts/pack_release.py`（REL-041～045）  
- 宝塔可选 `issue-fix-bot-worker` systemd 单元（本地消费平台队列）  
- 社区文件：`LICENSE`（PolyForm Noncommercial 1.0.0）、`CONTRIBUTING`、`SECURITY`、`COMMERCIAL`、Issue/PR 模板  

### Changed

- 根 README 改为 Source Available / 双路径（平台 vs 仅 Actions）入口  
