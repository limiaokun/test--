# Auto-fix 可见性控制台（非商用）

Written against: `2686a63`

## Evidence chain

- Surface: `issue_fix_bot/console.py` → `render_console_html`；`issue_fix_bot/controlplane.py` → `render_tenant_index` + `/t/<tenant>/`
- Problem: 现页按「Fleet 表 + Queue 表」运维壳组织；用户真实任务是 **看清自动修复在干什么、卡在哪、花了多少、以及推进/刷新相关操作**。当前 job 表只露 `id/repository/status/attempts/error`，未把 `client_payload` 里的 issue / mode 提成可读的「一次修复」；动作反馈仍是 `alert(JSON)`；Refresh 挂在 Queue 区块。
- Design evidence: README「本地 Web 控制台」；modes `fix|explain|ci_fix|review`（`RunContext` / webhook）；`QueueJob.client_payload`（归一化 issue_comment）；`post_status` / Draft PR / cost ledger 语义；审计 `docs/design-plans/00-audit-operator-console.md` Finding 1–3；用户定位：更好看到自动修复相关物与相关操作（非 SaaS）
- Owner: `render_console_html`（主壳）；`build_console_snapshot` / `_job_to_dict`（数据契约）；`render_tenant_index`（租户入口）
- Scope and affected surfaces: `console serve`、`controlplane` 租户控制台与索引；snapshot JSON 字段可扩展展示字段，不改 dispatch/agent 业务语义
- Uncertainty: 无已渲染截图；`client_payload` 在 ci_fix 路径字段形状需实现时对照 webhook/dispatch 样例确认；密度目视以本机 `console serve` 为准

## Design decision

把产品定位钉死为 **自动修复观察与操作台**（本机/自托管），不是通用运维仪表盘，更不是商用后台：

1. **主任务 = 一次修复**：进来先看「有哪些自动修复在排队/跑着/死了、对应哪个 issue、什么 mode、错在哪」
2. **辅信息 = 覆盖与成本**：哪些仓开了自动修复、今日花费是否触顶——服务「修得起 / 修得到」，不抢主视线
3. **相关操作就近**：推进队列（Run worker once）、整页刷新；结果进页内 result region，禁止 `alert(JSON)`
4. **一壳两面**：Chrome（品牌、版本、operator）+ Workspace（Fix runs 主区 / Coverage 次区）
5. **租户入口保持薄**：controlplane `/` 只做跳板；深度交互只在 `/t/<tenant>/`

商用排除：注册登录页、计费、组织成员、多产品导航、营销落地。

信息架构用语（对用户）：

| 旧运维词 | 控制台用语 | 含义 |
| --- | --- | --- |
| Queue jobs | Fix runs | 每一次自动修复/说明/评审任务 |
| Fleet | Coverage | 哪些仓库启用了自动修复及成本 |
| Run worker once | 推进一次 | 消费一条待修复任务 |
| Refresh | 刷新 | 重拉 snapshot |

实现层仍可保留 queue/fleet API 名；**页面文案与分区标题用 Fix runs / Coverage**。

## Interaction architecture

```text
┌──────────────────────────────────────────────────────────────┐
│  CHROME                                                      │
│  issue-fix-bot [/ tenant]    operator · v · generated       │
│  [刷新]                                                      │
├──────────────────────────────────────────────────────────────┤
│  FIX PULSE（一眼：修复健康）                                  │
│  pending · running · dead · daily cost / limit · backend     │
├──────────────────────────────────────────────────────────────┤
│  FIX RUNS（主区）                                            │
│  每次修复一行：repo · #issue · mode · status · attempts ·    │
│  updated · error 摘要                                        │
│  [推进一次]                                                  │
│  result region（processed / error，结构化，非 alert）         │
├──────────────────────────────────────────────────────────────┤
│  COVERAGE（次区，可更矮）                                    │
│  enabled/disabled · per-repo cost · note                     │
└──────────────────────────────────────────────────────────────┘
```

桌面：Pulse 通栏 → Fix runs 占主高 → Coverage 在下（或窄侧栏）。窄屏：Chrome → Pulse → Fix runs → Coverage 单列。

### 关键交互

| 用户意图 | 入口 | 反馈 |
| --- | --- | --- |
| 现在有没有修复在跑/堵着 | FIX PULSE | `dead>0` / 成本超限用 `--bad/--warn` |
| 看某次自动修复是啥 | FIX RUNS 行 | 展示 `#issue`、`mode`（fix/explain/review/ci_fix）、repo、status |
| 看失败原因 | 同行 `last_error` / reason | 截断 + title 全文；色：pending/warn、running/accent、succeeded/ok、failed\|dead/bad |
| 推进一条修复 | 推进一次 | 按钮 loading → result region；成功后轻量刷新 runs |
| 强制重拉 | Chrome 刷新 | 整页 reload |
| 看哪些仓能修、钱够不够 | COVERAGE | 行内 note；不弹层 |
| 调 JSON API | Chrome 次要链 `/api/status` | 不抢主按钮 |

### 状态

- **匿名 / 已鉴权**：Chrome 显示 `operator`；401 仍走浏览器 Basic（不自建登录页）
- **fleet_error**：Pulse/Coverage 顶部 err；Fix runs 仍可用（本地队列可独立）
- **empty runs**：文案改为「暂无自动修复任务。」；result region 空闲隐藏
- **worker in flight**：按钮 disabled + `推进中…`，防连点

### 数据契约（展示层最小扩展）

`_job_to_dict` / snapshot `jobs[]` 在现有字段上 **附加只读展示字段**（从 `client_payload` 尽力提取，缺失则空）：

- `issue_number` ← `client_payload.issue.number`（或等价）
- `issue_title` ← `client_payload.issue.title`（可选，表可截断）
- `mode` ← 已有 reason/`detect` 结果；若 payload 无显式 mode，可从 reason 前缀 `dispatch {mode}` 或评论体推断；推不出则显示 `—`
- 保留完整 `client_payload` 可不进 HTML 表（避免泄露过大 JSON）；API JSON 可继续带或不带，以现测为准

不在本计划内：拉 GitHub 实时 issue/PR 状态、嵌入 Agent 日志、商用 timeline。

## Reuse

- Colors: `--bg --text --muted --line --ok --bad --warn --accent`（`render_console_html` `:root`）
- Type: IBM Plex Sans / Mono
- Patterns: `.meta` dl、status 色 class、outline button、table
- Exemplar: `issue_fix_bot/console.py` `render_console_html`
- 新组合：仅「FIX PULSE」与「result region」；不引入组件库/卡片墙/紫色仪表盘

## Changes

1. `issue_fix_bot/console.py` → `_job_to_dict` + `build_console_snapshot` 消费者
   - Change: jobs 字典附加 `issue_number` / `issue_title` / `mode`（尽力提取）；HTML 表列改为 Fix runs 语义列
   - Preserve: 既有 job 字段与 `/api/status` 兼容（只增不删）
   - Verify: 有 payload 的 job 行可见 `#N` 与 mode；无字段时显示 `—` 不炸页

2. `issue_fix_bot/console.py` → `render_console_html`
   - Change: 重排为 Chrome / Fix pulse / Fix runs（主）/ Coverage（次）；刷新入 Chrome；`#worker-once` 文案「推进一次」，结果写入 `#worker-result`；去掉 `alert`；分区标题与空态文案按上表
   - Preserve: API 路径、token/色板、鉴权、`credentials: "same-origin"`、中英混排密度
   - Verify: 本机打开后 3 秒内能判断「有没有卡住的修复」；推进结果内联可见

3. `issue_fix_bot/controlplane.py` → `render_tenant_index`（及租户页标题）
   - Change: 与 console 共享 chrome token（可抽共享 CSS 字符串）；索引保持薄跳板
   - Preserve: `/t/<id>/webhook` 语义
   - Verify: `/` 与 `/t/<id>/` 顶栏一致

4. （可选后续）`GET /api/status` 局部轮询 Pulse + Fix runs
   - Change: 减少整页 Refresh
   - Preserve: 现有 JSON schema + 新增展示字段
   - Verify: 断网降级手动刷新

## Scope

- Inherit: `console serve`、`controlplane` 租户控制台
- Verify: Basic/Bearer；多租户路径前缀；`tests/test_console.py` 对新增 job 展示字段的断言
- Exclude: 商用账号/计费/OAuth、SPA/React 重写、改 webhook/agent/fix 语义、实时 GitHub issue 详情页、SQS

## Validation

- Product: 打开控制台 → 看见自动修复任务（issue/mode/status）→ 判断堵/挂 → 一键推进 → 结构化结果；再扫 Coverage 看仓与成本
- Interface: `/`、鉴权开/关、fleet_error、空 runs、dead>0、缺 payload 字段、desktop/mobile；worker 成功与 500
- System: 同一 CSS 变量；无第二套皮肤；主区是 Fix runs 不是 Fleet
- Repository: `uv run ruff check issue_fix_bot tests` → pass；`uv run pytest tests/test_console.py tests/test_controlplane.py` → pass

## Stop conditions

- Stop if 需求变成商用多租户 SaaS 壳
- Stop if 要换成完整 SPA/前端框架
- Stop if 控制台数据源离开 snapshot/queue 且无替代契约
- Stop if 产品目标改回「纯基础设施队列监控」而无需 issue/mode 可见性（需重开计划）

## Design documentation

- After acceptance and validation: 根目录 `DESIGN.md`（create-design-md）记录：自动修复观察台定位、Fix runs / Coverage IA、token、禁止 alert、商用排除
- 本计划不直接改 `DESIGN.md`

## Suggested build order

1. Snapshot：job 展示字段（issue/mode/title）
2. Fix runs 表 + 空态文案（主区）
3. Chrome + 刷新上移；result region 替换 alert；按钮「推进一次」
4. Fix pulse（一眼健康）
5. Coverage 降为次区；共享 chrome 到 controlplane 索引
6. （可选）局部 refresh
