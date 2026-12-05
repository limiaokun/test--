# Issue Fix Bot — Source Available 发布计划

> Issue Fix Bot — Source Available Release Plan

## 1. 发布目标

Issue Fix Bot 的目标不只是一个个人使用的 GitHub Action，而是一个可以由其他开发者自行部署、连接 GitHub 仓库并使用 AI Agent 处理 Issue 的自托管平台。

项目希望：

- 让个人开发者能够免费使用。
- 让非商业用户能够自行部署。
- 让开发者能够研究和修改源码。
- 建立公开 Issue 和贡献流程。
- 为未来商业授权留下空间。
### 1.1 发布定位

本项目采用公开源代码模式。

需要注意：

PolyForm Noncommercial 1.0.0 不属于 OSI 定义的 Open Source License。

因此，项目对外应准确使用：

- Source Available。
- Public Source Code。
- Self-hosted Platform。
不要直接宣传为 OSI 意义上的 Open Source Software。

## 2. 许可证策略

### 2.1 选择的许可证

PolyForm Noncommercial 1.0.0。

官方地址：

https://polyformproject.org/licenses/noncommercial/1.0.0

### 2.2 授权原则

预期允许：

- 个人学习。
- 个人研究。
- 非商业项目。
- 符合许可证定义的非商业使用。
- 在许可证允许范围内修改和再分发。
商业用途需要取得单独授权。

### 2.3 重要注意事项

不能简单理解为：

- 所有公司使用都一定违法。
- 只要没有收费就一定属于非商业。
- 只要是个人操作就一定属于非商业。
应根据许可证中的 Noncommercial 定义判断具体使用场景。

对于不确定的商业使用，应联系版权主体获得书面授权。

### 2.4 LICENSE 文件

仓库根目录必须提供官方完整许可证文本。

文件名：

建议直接使用官方许可证全文。

不能随意删减或自行改写官方条款。

### 2.5 版权声明

需要填写真实版权主体：

在正式公开前确认：

- 代码版权归属。
- 贡献者代码授权。
- 第三方依赖许可证。
- 商业授权主体。
- 未来是否需要 CLA。
不要虚构版权主体。

## 3. 仓库结构

建议整理为：

具体目录应根据当前代码结构调整，不应为了符合模板而盲目重构。

## 4. README 设计

README 是用户认识项目的第一入口。

建议包含：

- 项目简介。
- 核心功能。
- 产品截图。
- 架构图。
- 功能演示。
- 技术栈。
- 快速部署。
- GitHub App 配置。
- 模型配置。
- 安全说明。
- 许可证说明。
- 贡献方式。
### 4.1 项目简介

Issue Fix Bot 是一个自托管 AI GitHub Issue 自动处理平台。

开发者可以连接自己的 GitHub 仓库，在授权范围内使用 AI Agent：

- 分析 Issue。
- 生成代码修复。
- 审查 Pull Request。
- 分析 CI 失败。
- 创建 Draft Pull Request。
所有执行任务均由用户自己的部署环境完成。

### 4.2 README 需要明确的边界

必须明确：

- 不自动合并 PR。
- 不自动部署生产环境。
- Agent 生成的代码需要人工审查。
- 用户需要自行配置模型 API。
- 用户需要自行承担模型调用费用。
- 项目不会代管用户的 GitHub 凭证。

## 5. 用户部署体验

### 5.1 目标流程

### 5.2 Docker Compose

建议提供一键部署方式：

正式命令需要根据实际部署结构验证后再写入文档。

### 5.3 配置文件

必须提供：

示例配置不能包含真实凭证。

配置应至少涵盖：

- Database。
- Redis。
- GitHub App。
- OAuth。
- LLM Provider。
- Sandbox。
- Queue。
- Worker。
- Console。
### 5.4 首次启动检查

系统启动时检查：

- 数据库连接。
- Redis 连接。
- 数据库迁移。
- GitHub App 配置。
- 模型配置。
- Worker 状态。
- Sandbox 可用性。
未配置的能力应显示清晰提示。

## 6. GitHub App 发布准备

### 6.1 创建 GitHub App

需要准备：

- App Name。
- Homepage URL。
- Webhook URL。
- Webhook Secret。
- Private Key。
- Required Permissions。
- Subscribe Events。
### 6.2 权限设计

采用最小权限。

根据实际功能申请：

- Metadata。
- Issues。
- Pull Requests。
- Contents。
- Checks。
不使用的权限不要申请。

### 6.3 Installation 流程

用户通过平台登录后：

- 点击连接 GitHub。
- 安装 GitHub App。
- 选择授权仓库。
- 返回平台。
- 平台读取授权仓库。
- 用户选择需要管理的仓库。
- 平台创建 Repository 绑定关系。
### 6.4 撤销授权

用户卸载 GitHub App 后：

- 标记 Installation 失效。
- 停止该 Installation 的新任务。
- 阻止后续发布操作。
- 保留必要审计记录。
- 根据保留策略处理历史任务数据。

## 7. CI/CD 准备

建议建立：

### 7.1 Pull Request CI

检查：

- Lint。
- Type Check。
- Unit Tests。
- Integration Tests。
- Build。
- Dependency Security Scan。
### 7.2 Release Workflow

正式发布时：

- 校验版本号。
- 运行完整测试。
- 构建镜像。
- 生成 Release Notes。
- 创建 Git Tag。
- 发布 GitHub Release。
- 更新 Docker Image。
### 7.3 版本管理

采用语义化版本：

例如：

正式版本前允许使用：

## 8. 社区文件

### 8.1 CONTRIBUTING.md

说明：

- 如何 Fork。
- 如何创建分支。
- 如何提交 PR。
- Commit Message 规范。
- 如何运行测试。
- 代码风格。
- Issue 提交规范。
### 8.2 CODE_OF_CONDUCT.md

建立基本社区行为规范。

### 8.3 SECURITY.md

说明：

- 如何报告安全漏洞。
- 不要在公开 Issue 中披露未修复漏洞。
- 安全问题联系渠道。
- 安全响应流程。
### 8.4 ISSUE_TEMPLATE

至少提供：

- Bug Report。
- Feature Request。
- Security Report 指引。
### 8.5 PULL_REQUEST_TEMPLATE

要求贡献者说明：

- 改动目的。
- 影响范围。
- 测试方式。
- 是否涉及安全边界。
- 是否涉及数据库迁移。

## 9. 贡献者与商业授权

### 9.1 贡献流程

贡献者需要：

- 阅读 CONTRIBUTING.md。
- 遵守项目许可证。
- 提交符合要求的代码。
- 通过 CI。
- 由维护者审查。
- 合并后记录贡献。
### 9.2 CLA 与 DCO

如果未来需要商业双重授权，应提前明确贡献者授权方式。

DCO 主要用于确认贡献者有权提交贡献。

DCO 不等同于版权转让，也不自动授予维护者商业再授权权利。

如果需要商业再授权，建议由律师设计适当的 CLA 或其他版权授权安排。

### 9.3 商业授权

未来可以提供：

- 商业部署授权。
- 企业内部使用授权。
- 定制开发。
- 企业技术支持。
- 专属功能开发。
具体收费模式以后确定。

### 9.4 商业授权申请

建议建立：

内容包括：

- 商业使用场景。
- 联系方式。
- 授权申请流程。
- 需要提供的信息。
- 商业授权说明。
该文件只是申请说明，不是正式商业合同。

## 10. 发布前检查清单

### 代码

- 删除调试代码。
- 删除测试凭证。
- 删除个人数据。
- 删除本地路径。
- 检查 Git 历史敏感信息。
- 检查第三方依赖。
- 检查默认配置。
- 检查数据库迁移。
### 安全

- 完成基础安全审计。
- 验证 Agent 凭证隔离。
- 验证 Sandbox。
- 验证 Webhook 签名。
- 验证租户隔离。
- 验证 Patch 校验。
- 验证成本限制。
### 文档

- README。
- LICENSE。
- SECURITY。
- CONTRIBUTING。
- 部署文档。
- 配置文档。
- GitHub App 文档。
- 故障排查文档。
### 部署

- Docker Compose。
- 数据库迁移。
- Redis。
- Worker。
- Webhook。
- Console。
- Health Check。
- 数据持久化。
- 备份恢复。
### 发布

- 创建 GitHub Release。
- 创建版本 Tag。
- 发布镜像。
- 验证全新环境部署。
- 验证完整用户流程。

## 11. 推荐发布阶段

### Phase 1：内部整理

目标：

让现有项目可以被其他开发者理解。

完成：

- README。
- LICENSE。
- 项目结构整理。
- 配置模板。
- 基础部署文档。
### Phase 2：部署验证

目标：

让陌生用户能够独立部署。

完成：

- Docker Compose。
- 数据库初始化。
- GitHub App 配置。
- 模型配置。
- 首次任务测试。
### Phase 3：安全验证

目标：

避免公开部署存在明显安全问题。

完成：

- 安全审计。
- 权限检查。
- Sandbox 测试。
- 多租户测试。
- Webhook 测试。
### Phase 4：公开发布

目标：

正式开放仓库。

完成：

- 发布 Release。
- 发布 Docker 镜像。
- 建立 Issue 模板。
- 开放贡献流程。
- 发布路线图。
### Phase 5：社区运营

目标：

持续吸引用户和贡献者。

完成：

- 收集部署反馈。
- 修复高频问题。
- 建立版本更新节奏。
- 维护 Roadmap。
- 处理社区 PR。

## 12. 发布验收标准

满足以下条件后，才建议正式公开发布：

- 陌生开发者可以按照文档独立部署。
- 可以通过 GitHub 登录平台。
- 可以安装 GitHub App。
- 可以授权和选择仓库。
- 可以配置模型。
- 可以成功执行一个 Issue 修复任务。
- 可以查看任务状态和结果。
- 可以安全重试失败任务。
- 可以通过控制台管理仓库。
- 项目许可证和依赖许可证经过检查。

## 13. 最终原则

公开源代码不等于项目已经具备生产环境可靠性。

正式发布前，应优先保证：

- 部署可复现。
- 权限边界清晰。
- 凭证安全。
- 数据隔离。
- 故障可恢复。
- 文档准确。
- 许可证清晰。
先让开发者能够可靠地使用，再逐步扩大社区规模。
