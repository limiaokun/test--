# GitHub Issue 自动修复机器人：MVP 范围

## 1. 项目目标

搭建一个可在 GitHub 仓库中使用的 Issue 自动修复机器人：

1. 维护者在 Issue 下发布指定命令。
2. 机器人读取 Issue 和仓库代码。
3. Agent 修改代码并运行测试。
4. 机器人推送分支并创建 Draft Pull Request。
5. 维护者审查 PR 后决定是否合并。

当前能力：**每仓 Actions 执行、可选 App Webhook 中央门禁调度、文件/Redis 任务队列、本地/多租户运维控制面（可选操作员鉴权）、多模式命令、可选多模型 failover、Docker 沙箱、可选 GitHub App、fleet 策略与跨仓状态**。

---

## 2. 本期要做

### 2.1 触发方式

- 使用 GitHub Actions 监听 `issue_comment` 事件；可选经 App Webhook 校验后 `repository_dispatch` 触发同一流水线。
- 当评论包含 `@bot fix this`、`@bot explain` 或（PR 上）`@bot review` 时触发；CI 失败可由独立工作流触发 `ci_fix`。
- 仅允许具有仓库写权限的用户触发。
- 忽略机器人自己发布的评论，避免循环触发。

### 2.2 权限检查

- 调用 GitHub API 检查评论者权限。
- 允许：仓库 Owner、Member、Collaborator 等具有写权限的用户。
- 拒绝：外部用户、只读用户、未知用户。
- 无权限时不执行 Agent，并返回明确提示。

### 2.3 Issue 与仓库上下文读取

- 读取 Issue 标题、正文和相关评论。
- 读取仓库默认分支或 Issue 对应分支。
- 读取仓库中的机器人配置文件。
- 配置文件至少支持：
  - 测试命令
  - 允许修改的路径
  - 禁止修改的路径
  - 最大执行步数
  - 超时时间

### 2.4 Agent 代码修改

- 使用 Python 编写控制逻辑。
- 使用 `mini-swe-agent` 作为 Agent 核心。
- 通过 LiteLLM 接入一个模型提供商。
- Agent 可以：
  - 阅读仓库文件
  - 搜索相关代码
  - 修改文件
  - 运行测试命令
  - 根据测试结果继续修复
- Agent 不直接获得 GitHub 写权限。

### 2.5 测试与补丁生成

- 根据仓库配置运行测试。
- 测试失败时允许 Agent 在限制步数内继续修复。
- 生成统一的 `changes.patch` 补丁文件。
- 保存 Agent 执行日志，便于排查问题。
- 日志中不得包含 API Key、GitHub Token 等密钥。

### 2.6 分支与 PR 创建

- 使用独立 Job 执行写操作。
- 分支命名规则：`bot/issue-<issue-number>`。
- 将补丁应用到干净的基础分支。
- 推送分支到远程仓库。
- 创建 **Draft Pull Request**。
- PR 标题和正文包含：
  - 对应 Issue 编号
  - 修改摘要
  - 测试结果
  - 注意事项

### 2.7 状态反馈

机器人在 Issue 下发布状态评论：

- 已受理任务
- 正在分析代码
- 测试通过，正在创建 PR
- 创建失败
- 测试失败
- 无权限或配置错误

### 2.8 安全与资源限制

- Agent Job 仅拥有只读权限。
- GitHub 写 Token 仅存在于 PR 发布 Job。
- 禁止修改 `.github/workflows/`、`.git/` 等敏感路径。
- 设置最大执行步数。
- 设置超时时间。
- 设置同一 Issue 的并发限制，避免重复任务。
- 默认不自动合并 PR。

### 2.9 基础测试

- 为命令解析、权限检查、配置读取、补丁生成等逻辑编写单元测试。
- 使用 Mock 数据测试 GitHub API 调用。
- 至少准备一个演示仓库，用于验证完整流程。

---

## 3. 本期不做

### 3.1 自动化范围

- 不自动处理所有新 Issue。
- 不自动回复所有 Issue。
- 不支持任意自然语言命令。
- 当前支持 `@bot fix this`、`@bot explain`、`@bot review` 与 CI 自动修复；不支持任意自然语言命令。
- 不支持 Issue 创建后立即自动触发。

### 3.2 代码合并与发布

- 不自动合并 PR。
- 不自动部署项目。
- 不自动发布版本。
- 不自动修改默认分支。
- 不自动关闭 Issue。

### 3.3 多仓库与多租户

- 不做商业托管 SaaS / 完整账号体系（自托管 token 多操作员鉴权除外）。
- 不做组织级权限系统。
- 不做用户注册和登录（OAuth/SSO 等）。

### 3.4 复杂 Agent 能力

- 不做多 Agent 协作。
- 不做子 Agent 并行任务。
- 不做长期记忆。
- 不做向量数据库。
- 不做模型微调。
- 不训练专用代码模型。

### 3.5 平台与运维

- 不支持 GitLab。
- 不支持自建 Git 服务。
- 不搭建 Kubernetes 集群。
- 不引入云厂商队列 SaaS（SQS 等；可选 Redis 队列除外）。
- 不引入分布式任务调度。
- 不建设生产级监控平台。

### 3.6 高级安全能力

- 不做完整的提示注入检测系统。
- 不做复杂网络白名单。
- 不做独立虚拟机级沙箱。
- 不承诺防止所有 Agent 越权行为。

---

## 4. 安全边界

第一版依赖以下边界保证基本安全：

1. 只有仓库维护者可以触发。
2. Agent 与 GitHub 写权限隔离。
3. 所有修改最终以 Draft PR 形式呈现。
4. 敏感路径禁止修改。
5. 执行步数和超时受限。
6. 不将密钥写入 Prompt、仓库文件或日志。

> Issue 内容属于不可信输入。第一版不追求完全防御提示注入，而是通过“维护者触发 + 写权限隔离 + 人工审查”降低风险。

---

## 5. MVP 验收标准

满足以下条件，认为第一版完成：

- [x] 维护者在 Issue 下评论 `@bot fix this` 后能够触发任务。
- [x] 无写权限的用户无法触发写操作。
- [x] 机器人能够读取 Issue 和仓库代码。
- [x] Agent 能够修改至少一个真实代码问题。
- [x] 机器人能够运行仓库配置的测试命令。
- [x] 测试通过后能够生成补丁。
- [x] 机器人能够推送分支并创建 Draft PR。
- [x] PR 中包含 Issue 编号、修改摘要和测试结果。
- [x] 失败时能够在 Issue 下收到明确反馈。
- [x] 日志中不包含密钥。
- [x] 重复触发不会产生多个并发任务。

---

## 6. 技术选型摘要

| 模块 | 选型 |
|---|---|
| 主语言 | Python 3.11+ |
| 包管理 | uv |
| 触发层 | GitHub Actions |
| GitHub API | PyGithub |
| Git 操作 | subprocess + git |
| Agent 核心 | mini-swe-agent |
| 模型接入 | LiteLLM |
| 模型数量 | 主模型 + 可选 fallback / 按模式覆盖 |
| 本地沙箱 | Docker |
| 测试 | pytest + ruff |
| 状态存储 | GitHub Issue 评论、Label、分支 |

---

## 7. 后续候选功能

### 已完成

- [x] `@bot explain`：只读分析并回复 Issue。
- [x] CI 失败自动修复。
- [x] 更完善的沙箱隔离。
- [x] PR 自动审查（`@bot review`）。
- [x] 成本统计和配额管理。
- [x] 多模型自动切换（`fallback_models` / `mode_models`）。

### 已完成的短线收尾

- [x] `@bot status` CLI 子命令（演示 Issue #3）。
- [x] 文档/分支收尾：清理过期 `bot/**` 分支、本地代理说明。
- [x] GitHub App 可选鉴权（installation token + Actions 回退 `GITHUB_TOKEN`）。
- [x] 多仓库最小版：`issue-fix-bot.fleet.yml` 默认值/按仓覆盖 + `repos list|show`。
- [x] App Webhook 最小版：签名校验 + `webhook serve|handle` → `repository_dispatch` + 评论去重。
- [x] 多仓库中央调度最小版：fleet 门禁分发、按仓 App token、`fleet status` 成本汇总。
- [x] 本地任务队列最小版：文件队列、`queue_max_inflight`、退避重试、`queue worker`。
- [x] 分布式队列最小版：可选 `queue_backend: redis`（`ISSUE_FIX_BOT_REDIS_URL` / `--extra redis`）。
- [x] 本地 Web 控制台最小版：`console serve` 展示 fleet/queue，附 `/api/status`。
- [x] 多租户控制面最小版：`controlplane serve` 按 `/t/<tenant>/…` 路由 webhook/console/worker。
- [x] 控制台鉴权最小版：Bearer/Basic/`X-Operator-Token`，支持多操作员 token。

### 中线候选

- （中线已收完；后续见长线。）

### 长线候选

- 商业托管 SaaS 与计费 / 完整账号体系。
- 云厂商队列（SQS 等；当前支持文件 + Redis）。

### 明确后置（见「本期不做」）

- 自动合并/部署、多 Agent、向量记忆、K8s/生产监控、完整提示注入检测、VM 级沙箱。
