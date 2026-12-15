# Multica 风格控制台重构

参考：`multica-ai/multica`，提交 `de12493`（2026-12-15），版本 `0.2.0`。

## 目标

把现有控制台从「蓝色 SaaS 卡片 + 单列任务列表」改成 Multica 式的团队工作台：
左侧图标导航 + 上下文侧栏 + 白色内容卡片；主区以任务看板/实体详情为中心，右侧属性面板承
载状态、仓库、成本与运行信息。保留现有后端 API、认证与全部高级工具页面。

## 信息架构映射

| Multica | Issue Fix Bot | 说明 |
| --- | --- | --- |
| Workspace | 租户 / 工作区 | 现有 tenant，侧栏顶部展示 |
| Inbox | 收件箱 | 失败、可恢复、需要人工处理的任务 |
| Issues | 任务 | `PlatformTask`：修复、解释、审查、CI 修复 |
| Issue board | 任务看板 | 按 pending/running/succeeded/attention 分列 |
| Issue detail | 任务详情 | 左主区 + 右属性面板 + 活动时间线 |
| Team / Agents | 智能体 | Agent Template + Instance + Execution |
| Projects | 仓库 | GitHub 绑定仓库，按仓库聚合任务 |
| Usage | 用量 | 成本、预算、按模型/模式/仓库分布 |
| Settings | 设置 | 复用现有模型与账户设置 |
| Advanced | 高级工具 | 现有平台域页面保持不变 |

## 页面结构

### 应用外壳

```text
┌──────┬────────────────────────────────────────────────────────────┐
│ Rail │ 内容卡片（圆角、细边框、白底）                              │
│ 56px │ ┌────────────┬───────────────────────────────────────────┐ │
│      │ │ 上下文侧栏  │ PageHeader（面包屑 + 操作）                 │ │
│      │ │ 240px      │ ─────────────────────────────────────────  │ │
│      │ │            │ 主内容 / 看板 / 详情三栏                    │ │
│      │ └────────────┴───────────────────────────────────────────┘ │
└──────┴────────────────────────────────────────────────────────────┘
```

- 外层 `--app-shell`（暖灰），内容卡片 `--page-canvas`（白），圆角 12px、1px 边框、轻阴影。
- Rail：工作台、收件箱（带待处理数）、任务、智能体、用量；底部帮助、设置、头像。
- 侧栏：工作区身份；视图（我的任务 / 全部任务 / 需要处理）；仓库列表；资源（智能体、技能、运行策略、高级工具）；底部账户。
- 移动端：隐藏 rail 与侧栏，使用底部四项导航，内容满宽。

### 任务看板

- 四列：排队中、处理中、已完成、需要处理。
- 列头：状态点 + 名称 + 数量 + `+`。
- 卡片：任务短号（`#42` 或 `IFB-xxxx`）、标题、仓库标签、模式、状态/错误摘要、更新时间。
- 工具栏：视图切换（看板/列表）、状态筛选、搜索、刷新、新建任务。
- 列表视图：紧凑行，状态点、标题、仓库、模式、更新时间、右侧操作。

### 任务详情

- 面包屑：`任务 / #42`。
- 主列：大标题、元信息、任务说明（mode/reason/last_error）、活动时间线（创建、排队、尝试、完成/失败）、AI 结果（复用 `parseTaskResult`）、产物折叠面板、重试/取消操作。
- 右栏：属性（状态、仓库、模式、Issue、队列 Job、尝试次数、成本、模型、测试、Agent 状态、创建/更新时间、任务 ID 复制、GitHub Run 外链）。

### 智能体

- `/team`：智能体卡片网格；顶部统计（在线/运行中、7 日运行、成功率）；每张卡展示名称、角色、模型、最近运行、状态。
- `/team/:templateId`：左主区（简介、当前运行、最近工作表格），右属性面板（状态、模型、最大步数、成本上限、超时、能力、工具）。

### 仓库与用量

- `/repositories`：仓库卡片网格，展示启用状态、默认分支、任务数、进行中、最近活动、按仓库成本；支持筛选与启停。
- `/usage`：今日/本周/本月/预算 KPI，预算进度条，按模型/模式条形分布，按仓库榜单，最近成本明细。

## 视觉规范（从 Multica 适配）

- 中性色：`app-shell #f2f2f1`、`page-canvas #ffffff`、`surface #fbfbfa`、`border #e9e9e6`、正文 `#1b1b1f`、次要 `#71717a`、弱化 `#9b9ba3`。
- 品牌蓝 `#2f6feb`，成功 `#1f9d63`，警告 `#c98a1b`，危险 `#d24b4b`。
- 字体：Inter / system-ui / PingFang SC；正文 13–14px，标题 20–28px，字距收紧。
- 圆角：卡片 10–12px，按钮 8px，标签 6px；边框 1px，阴影极轻。
- 间距：页面内边距 20–24px；卡片内边距 12–16px；看板列宽 280px。

## 后端

复用现有接口，不新增数据库表：

- `GET /api/console/bootstrap`：首屏聚合接口，一次返回 overview、tasks（含 recovery）、
  repositories（含任务统计）与 model settings；前端优先调用，404 时回退旧接口。
- `GET /api/overview`：工作台 KPI、健康、成本汇总。
- `GET /api/tasks`、`GET /api/tasks/{id}`、`GET /api/tasks/{id}/artifacts/{kind}`：任务与产物。
- `GET /api/agents/templates`、`/instances`、`/executions`：智能体与运行；executions 支持
  `limit`、`agent_instance_id`、`orchestration_run_id`、`template_id` 过滤。
- `GET /api/repositories`：仓库基础信息 + `task_count`、`active_task_count`、`last_task_at`。
- `GET /api/costs`：用量与成本。

前端通过 `WorkspaceProvider` 在布局层聚合数据；bootstrap 成功后侧栏与页面共享同一份
overview/tasks/repositories/model settings，避免四个重复请求。

## 非目标

- 不引入 Multica 的 dnd-kit 拖拽、评论/富文本、多人协作、计费与工作流编辑。
- 不改动现有平台域 API 语义；高级工具页面保持原样。
