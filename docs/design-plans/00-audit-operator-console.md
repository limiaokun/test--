# Audit: issue-fix-bot auto-fix console

Written against: `2686a63`

Skills used: `ui-skills-root` → `improve-ui`（规划向；商用 SaaS 明确排除）

## Design language

- Audited surface: 本地自动修复观察台 `GET /`（`issue_fix_bot/console.py` → `render_console_html`）；同族页面含 control plane 租户索引 `render_tenant_index`（`issue_fix_bot/controlplane.py`）
- Design sources: 内联 CSS token（`--bg/--text/--muted/--line/--ok/--bad/--warn/--accent`）、IBM Plex Sans/Mono、README「本地 Web 控制台」；用户定位——看见自动修复相关物与相关操作
- Documented decisions: 本机面板；主任务是 Fix runs（issue/mode/status），辅信息是 Coverage（仓启停/成本）；可触发推进队列；可选 token 鉴权；`/health` 公开；非商用 SaaS
- Governing owners and consumers: `render_console_html` 被 `console serve` 与 `controlplane` 的 `/t/<tenant>/` 复用；索引页 `render_tenant_index` 仅 controlplane `/`
- Explicit exceptions: None documented

## Findings

| # | Problem | Evidence | Proposed change | Scope | Confidence |
| --- | --- | --- | --- | --- | --- |
| 1 | 主任务被运维表结构淹没：页按 Fleet→Queue 组织，未把「一次自动修复」当作主行 | Contract：用户目标是看见自动修复相关物；`_job_to_dict` 只序列化 id/repo/status/attempts/error，不暴露 `client_payload` 内 issue/mode（`console.py`）。Runtime：主表列无法回答「修的是哪个 issue、哪种 mode」。Correction：以 Fix runs 为主区，行内展示 issue/mode；Fleet 降为 Coverage 次区。 | `render_console_html` + `_job_to_dict` | high |
| 2 | Worker 结果用 `alert(JSON)` 呈现 | Contract：其余信息用 `dl`/`table` 结构化；worker 成功路径 `alert(JSON.stringify(data))`。Runtime：`#worker-once` 仅此反馈。Correction：页内 result region；按钮文案改为「推进一次」。 | Fix runs actions + result region | high |
| 3 | 索引页与控制台两套平行 chrome | Contract：同属 issue-fix-bot 壳；`render_tenant_index` 与 console 双轨 CSS。Runtime：`/t/<id>/` 嵌 console，`/` 用索引模板。Correction：共享 chrome token + 顶栏。 | `console.py` + `controlplane.py` 呈现层 | medium |

## Improve first

**Finding 1（自动修复可见性 / 信息架构）**：先把主区改成 Fix runs（issue · mode · status），Coverage 与成本退居其次；再叠 Finding 2 的推进反馈与 Finding 3 的壳层统一。不做商用账号/计费/SaaS 壳。完整执行说明见 `docs/design-plans/operator-console-interaction.md`。
