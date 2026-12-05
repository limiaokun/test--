# Changelog

本文件记录面向使用者的显著变更。格式参考 [Keep a Changelog](https://keepachangelog.com/)，版本号遵循项目 `pyproject.toml`。

## [Unreleased]

### Added

### Changed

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
