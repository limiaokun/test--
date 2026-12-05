# 控制台重设计 · 阶段 0 审查结论（压缩版）

依据：`Issue-Fix-Bot-Console-Redesign.md`；用户指令：推翻旧单页并开始修改；文案尽量中文；日期用正常年月日。

## 当前架构

- 后端：`issue_fix_bot/console.py` 自带 `ThreadingHTTPServer`
- 前端：内联 HTML/CSS/JS（单页），无独立前端工程
- 启动：`issue-fix-bot console serve`
- controlplane：复用 `render_console_html`，路径前缀改写

## 真实 API（已存在）

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/health` | 探活（公开） |
| GET | `/` | 旧 HTML 控制台 |
| GET | `/api/status` | 快照：fleet、queue、jobs、operator、generated_at |
| POST | `/api/queue/worker-once` | 推进一次；返回 `{ok, processed, operator}` |

`/api/status` 中 jobs 已含：`issue_number` / `issue_title` / `mode` 等展示字段。

## 缺失 API（缺口，前端不得伪造）

| 候选 | 状态 |
| --- | --- |
| `/api/tasks`、`/api/tasks/{id}`、logs | 无；Tasks 详情仅能用 status 里的 job 字段 |
| Agent/Test/Model/Cost/Sandbox 运行产物查询 | 无 |
| `/api/repositories` 独立接口 | 无；用 status.fleet.repositories |
| `/api/fleet/status` | 无；嵌在 status.fleet |
| `/api/costs` 明细（按模型/模式） | 无；仅有 fleet 日成本汇总 |
| `/api/monitoring` / Worker 心跳 | 无；Worker 状态只能标「未知」 |
| Operation ID / 执行历史查询 | 无 |

## 必须保留

- Python CLI、Webhook、Queue、Agent、鉴权、controlplane 业务逻辑
- 现有 API 路径与响应字段（可增不可破坏）

## 推荐实施结构

新建 `frontend/`（Vite + React + TS + Tailwind），由 `console serve` 托管 `frontend/dist`；子路由 SPA fallback。旧内联页推翻。

## 风险

- controlplane HTML 注入需后续对齐 SPA base path
- 无假数据；缺能力页面显示空状态 + 接口缺口说明
