from __future__ import annotations

import html
import json
import mimetypes
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from issue_fix_bot import __version__
from issue_fix_bot.auth import AuthDirectory, authenticate_request, unauthorized_headers
from issue_fix_bot.cost import format_usd
from issue_fix_bot.dispatch import FleetStatusReport, collect_fleet_status
from issue_fix_bot.github_events import detect_bot_mode
from issue_fix_bot.queue import QueueJob, create_job_queue, load_queue_settings

_DISPATCH_MODE_RE = re.compile(r"^dispatch\s+(\w+)", re.IGNORECASE)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class ConsoleSnapshot:
    generated_at: str
    version: str
    repo_root: str
    fleet: dict[str, Any] | None
    fleet_error: str | None
    queue: dict[str, Any]
    jobs: list[dict[str, Any]]
    worker: dict[str, Any] | None = None
    sandbox: dict[str, Any] | None = None
    webhook: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sandbox_status(repo_root: Path) -> dict[str, Any]:
    try:
        from issue_fix_bot.sandbox_lease import sandbox_health

        return sandbox_health(repo_root)
    except Exception as exc:  # noqa: BLE001
        return {"docker_available": False, "active_leases": 0, "error": str(exc)}


def _issue_fields(payload: dict[str, Any]) -> tuple[int | None, str | None]:
    issue = payload.get("issue")
    if not isinstance(issue, dict):
        return None, None
    number = issue.get("number")
    title = issue.get("title")
    issue_number = int(number) if isinstance(number, int) else None
    issue_title = str(title) if isinstance(title, str) and title else None
    return issue_number, issue_title


def _mode_from_job(*, reason: str, payload: dict[str, Any]) -> str | None:
    match = _DISPATCH_MODE_RE.match(reason or "")
    if match:
        return match.group(1).lower()
    comment = payload.get("comment")
    if isinstance(comment, dict):
        body = comment.get("body")
        if isinstance(body, str) and body:
            detected = detect_bot_mode(body)
            if detected:
                return detected
    explicit = payload.get("mode")
    if isinstance(explicit, str) and explicit:
        return explicit.lower()
    return None


def _job_to_dict(job: QueueJob) -> dict[str, Any]:
    payload = job.client_payload if isinstance(job.client_payload, dict) else {}
    issue_number, issue_title = _issue_fields(payload)
    return {
        "id": job.id,
        "repository": job.repository,
        "status": job.status,
        "delivery_id": job.delivery_id,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "next_attempt_at": job.next_attempt_at,
        "last_error": job.last_error,
        "reason": job.reason,
        "issue_number": issue_number,
        "issue_title": issue_title,
        "mode": _mode_from_job(reason=job.reason, payload=payload),
        "worker_id": job.worker_id,
        "started_at": job.started_at,
        "last_heartbeat_at": job.last_heartbeat_at,
        "lease_expires_at": job.lease_expires_at,
    }


def _fleet_to_dict(report: FleetStatusReport) -> dict[str, Any]:
    return {
        "fleet_path": str(report.fleet_path) if report.fleet_path else None,
        "enabled_count": report.enabled_count,
        "disabled_count": report.disabled_count,
        "fleet_daily_cost_usd": report.fleet_daily_cost_usd,
        "fleet_daily_cost_limit": report.fleet_daily_cost_limit,
        "fleet_daily_cost_over": (
            report.fleet_daily_cost_limit is not None
            and report.fleet_daily_cost_usd >= report.fleet_daily_cost_limit
        ),
        "platform_allowlist_active": report.platform_allowlist_active,
        "repositories": [
            {
                "repository": row.repository,
                "installation_id": row.installation_id,
                "private": row.private,
                "enabled": row.enabled,
                "disabled_reason": row.disabled_reason,
                "daily_cost_usd": row.daily_cost_usd,
                "daily_cost_limit": row.daily_cost_limit,
                "cost_error": row.cost_error,
                "bound": row.bound,
                "source": row.source,
            }
            for row in report.repositories
        ],
    }


def build_console_snapshot(
    *,
    repo_root: Path,
    fleet_path: Path | None = None,
    include_costs: bool = True,
    job_limit: int = 50,
    collect_fleet=collect_fleet_status,
) -> ConsoleSnapshot:
    settings = load_queue_settings(repo_root=repo_root, fleet_path=fleet_path)
    queue = create_job_queue(settings)
    stats = queue.stats()
    jobs = sorted(queue.list_jobs(), key=lambda item: item.updated_at, reverse=True)[:job_limit]

    fleet_data: dict[str, Any] | None = None
    fleet_error: str | None = None
    try:
        report = collect_fleet(
            repo_root=repo_root,
            fleet_path=fleet_path,
            include_costs=include_costs,
        )
        fleet_data = _fleet_to_dict(report)
    except Exception as exc:  # noqa: BLE001 - console must render without App creds
        fleet_error = f"{type(exc).__name__}: {exc}"

    from issue_fix_bot.webhook_heartbeat import read_webhook_heartbeat
    from issue_fix_bot.worker_heartbeat import read_worker_heartbeat

    worker = read_worker_heartbeat(repo_root)
    webhook = read_webhook_heartbeat(repo_root)
    return ConsoleSnapshot(
        generated_at=_utc_now_iso(),
        version=__version__,
        repo_root=str(repo_root.resolve()),
        fleet=fleet_data,
        fleet_error=fleet_error,
        queue={
            "enabled": settings.enabled,
            "backend": settings.backend,
            "directory": str(stats.directory),
            "location": stats.location or str(stats.directory),
            "max_inflight": settings.max_inflight,
            "max_attempts": settings.max_attempts,
            "retry_backoff_seconds": settings.retry_backoff_seconds,
            "lease_seconds": settings.lease_seconds,
            "pending": stats.pending,
            "running": stats.running,
            "succeeded": stats.succeeded,
            "failed": stats.failed,
            "dead": stats.dead,
        },
        jobs=[_job_to_dict(job) for job in jobs],
        worker=worker,
        sandbox=_sandbox_status(repo_root),
        webhook=webhook,
    )


_STATUS_ZH = {
    "pending": "排队中",
    "running": "进行中",
    "succeeded": "已成功",
    "failed": "已失败",
    "dead": "已放弃",
}
_MODE_ZH = {
    "fix": "修复",
    "explain": "说明",
    "review": "评审",
    "ci_fix": "CI修复",
}


def _dash(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return html.escape(str(value))


def _format_display_time(value: str | None) -> str:
    if not value:
        return "—"
    text = str(value).strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return html.escape(text)
    if dt.tzinfo is not None:
        dt = dt.astimezone()
    return html.escape(dt.strftime("%Y年%m月%d日 %H:%M"))


def _status_label(status: str) -> str:
    return _STATUS_ZH.get(status, status or "—")


def _mode_label(mode: Any) -> str:
    if mode is None or mode == "":
        return "—"
    key = str(mode).lower()
    return _MODE_ZH.get(key, str(mode))


def _issue_cell(job: dict[str, Any]) -> str:
    number = job.get("issue_number")
    title = job.get("issue_title")
    if number is None:
        return "—"
    label = f"#{number}"
    if title:
        escaped_title = html.escape(str(title))
        return (
            f'<span title="{escaped_title}"><code>{html.escape(label)}</code> '
            f'<span class="muted-inline">{escaped_title}</span></span>'
        )
    return f"<code>{html.escape(label)}</code>"


def _note_cell(job: dict[str, Any]) -> str:
    note = job.get("last_error") or job.get("reason") or ""
    if not note:
        return "—"
    text = str(note)
    return f'<span title="{html.escape(text)}">{html.escape(text)}</span>'


def render_console_html(snapshot: ConsoleSnapshot, *, operator: str | None = None) -> str:
    def money(value: float | None) -> str:
        if value is None:
            return "—"
        return format_usd(value)

    queue = snapshot.queue
    fleet = snapshot.fleet or {}
    cost_over = bool(fleet.get("fleet_daily_cost_over"))
    dead = int(queue.get("dead") or 0)
    pending = int(queue.get("pending") or 0)
    running = int(queue.get("running") or 0)
    operator_label = operator or "匿名"
    queue_on = "开" if queue.get("enabled") else "关"

    pulse_cost = money(fleet.get("fleet_daily_cost_usd")) if snapshot.fleet else "—"
    if snapshot.fleet and fleet.get("fleet_daily_cost_limit") is not None:
        pulse_cost = f"{pulse_cost} / {money(fleet.get('fleet_daily_cost_limit'))}"
    if cost_over:
        pulse_cost += ' <span class="warn">已超限</span>'

    pulse_bits = [
        f'<div class="pulse-item"><span class="pulse-label">排队中</span>'
        f'<span class="pulse-value st-pending">{pending}</span></div>',
        f'<div class="pulse-item"><span class="pulse-label">进行中</span>'
        f'<span class="pulse-value st-running">{running}</span></div>',
        f'<div class="pulse-item"><span class="pulse-label">已放弃</span>'
        f'<span class="pulse-value {"st-dead" if dead else ""}">{dead}</span></div>',
        f'<div class="pulse-item"><span class="pulse-label">今日花费</span>'
        f'<span class="pulse-value">{pulse_cost}</span></div>',
        f'<div class="pulse-item"><span class="pulse-label">队列后端</span>'
        f'<span class="pulse-value">'
        f"{html.escape(str(queue.get('backend') or 'file'))}</span></div>",
    ]

    coverage_block: list[str] = []
    if snapshot.fleet_error:
        coverage_block.append(f'<p class="err">{html.escape(snapshot.fleet_error)}</p>')
    elif snapshot.fleet:
        coverage_block.append("<dl class='meta'>")
        coverage_block.append(
            f"<dt>配置路径</dt><dd>{html.escape(str(fleet.get('fleet_path') or '（无）'))}</dd>"
        )
        coverage_block.append(
            f"<dt>仓库</dt><dd>{fleet['enabled_count']} 已启用 / "
            f"{fleet['disabled_count']} 已停用</dd>"
        )
        coverage_block.append("</dl>")
        coverage_block.append("<table><thead><tr>")
        for head in ("仓库", "可见性", "自动修复", "今日花费", "限额"):
            coverage_block.append(f"<th>{head}</th>")
        coverage_block.append("</tr></thead><tbody>")
        for row in fleet.get("repositories") or []:
            visibility = "私有" if row.get("private") else "公开"
            state_class = "enabled" if row.get("enabled") else "disabled"
            state = "已启用" if row.get("enabled") else "已停用"
            cost = money(row.get("daily_cost_usd"))
            if row.get("cost_error"):
                cost = "错误"
            coverage_block.append(
                "<tr>"
                f"<td>{html.escape(row.get('repository') or '')}</td>"
                f"<td>{visibility}</td>"
                f"<td class='{state_class}'>{state}</td>"
                f"<td>{cost}</td>"
                f"<td>{money(row.get('daily_cost_limit'))}</td>"
                "</tr>"
            )
            if row.get("disabled_reason") or row.get("cost_error"):
                note = row.get("disabled_reason") or row.get("cost_error") or ""
                coverage_block.append(
                    f"<tr class='note'><td colspan='5'>{html.escape(str(note))}</td></tr>"
                )
        coverage_block.append("</tbody></table>")
    else:
        coverage_block.append("<p class='sub'>暂无覆盖数据。</p>")

    job_rows: list[str] = []
    for job in snapshot.jobs:
        status = job.get("status") or ""
        job_rows.append(
            "<tr>"
            f"<td><code>{html.escape(str(job['id'])[:8])}</code></td>"
            f"<td>{html.escape(job.get('repository') or '')}</td>"
            f"<td>{_issue_cell(job)}</td>"
            f"<td>{html.escape(_mode_label(job.get('mode')))}</td>"
            f"<td class='st-{html.escape(status)}'>"
            f"{html.escape(_status_label(status))}</td>"
            f"<td>{job.get('attempts')}/{job.get('max_attempts')}</td>"
            f"<td>{_format_display_time(job.get('updated_at'))}</td>"
            f"<td>{_note_cell(job)}</td>"
            "</tr>"
        )
    if not job_rows:
        job_rows.append('<tr><td colspan="8">暂无自动修复任务。</td></tr>')

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>issue-fix-bot · 自动修复控制台</title>
  <style>
    :root {{
      --bg: #0f1419;
      --panel: #171d25;
      --text: #e7ecf1;
      --muted: #8b9aab;
      --line: #2a3441;
      --ok: #3d9a6a;
      --bad: #c45454;
      --warn: #c4933a;
      --accent: #4f8fbf;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font: 15px/1.5 "IBM Plex Sans", "Segoe UI", sans-serif;
      background:
        radial-gradient(1200px 500px at 10% -10%, #1a2a38 0%, transparent 60%),
        var(--bg);
      color: var(--text);
    }}
    .chrome {{
      position: sticky;
      top: 0;
      z-index: 10;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      flex-wrap: wrap;
      padding: 0.85rem 1.25rem;
      border-bottom: 1px solid var(--line);
      background: color-mix(in srgb, var(--bg) 88%, transparent);
      backdrop-filter: blur(8px);
    }}
    .chrome-brand {{
      display: flex;
      flex-direction: column;
      gap: 0.15rem;
      min-width: 0;
    }}
    .chrome-brand h1 {{
      margin: 0;
      font: 600 1.15rem/1.2 "IBM Plex Sans", "Segoe UI", sans-serif;
      letter-spacing: -0.02em;
    }}
    .chrome-actions {{
      display: flex;
      align-items: center;
      gap: 0.75rem;
      flex-wrap: wrap;
    }}
    main {{ max-width: 1100px; margin: 0 auto; padding: 1.25rem 1.25rem 3rem; }}
    .sub {{ color: var(--muted); margin: 0; }}
    .muted-inline {{
      color: var(--muted);
      font-size: 0.85em;
      margin-left: 0.35rem;
    }}
    .pulse {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(7.5rem, 1fr));
      gap: 0.75rem;
      margin: 0 0 0.5rem;
      padding: 1rem;
      background: var(--panel);
      border: 1px solid var(--line);
    }}
    .pulse-item {{ display: flex; flex-direction: column; gap: 0.2rem; }}
    .pulse-label {{ color: var(--muted); font-size: 0.8rem; }}
    .pulse-value {{ font: 600 1.05rem/1.2 "IBM Plex Mono", Consolas, monospace; }}
    section {{
      margin-top: 1.5rem;
      padding-top: 1.25rem;
      border-top: 1px solid var(--line);
    }}
    h2 {{ margin: 0 0 0.35rem; font-size: 1.05rem; font-weight: 600; }}
    .section-lead {{ color: var(--muted); margin: 0 0 0.85rem; font-size: 0.92rem; }}
    .meta {{
      display: grid;
      grid-template-columns: 7rem 1fr;
      gap: 0.25rem 0.75rem;
      margin: 0 0 1rem;
    }}
    .meta dt {{ color: var(--muted); }}
    .meta dd {{ margin: 0; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
    th, td {{
      text-align: left;
      padding: 0.45rem 0.4rem;
      border-bottom: 1px solid var(--line);
      vertical-align: top;
    }}
    th {{ color: var(--muted); font-weight: 500; }}
    .enabled {{ color: var(--ok); }}
    .disabled {{ color: var(--bad); }}
    .st-succeeded {{ color: var(--ok); }}
    .st-failed, .st-dead {{ color: var(--bad); }}
    .st-running {{ color: var(--accent); }}
    .st-pending {{ color: var(--warn); }}
    .warn {{ color: var(--warn); font-weight: 600; }}
    .err {{ color: var(--bad); }}
    .note td {{ color: var(--muted); border-bottom: none; padding-top: 0; }}
    code {{ font-family: "IBM Plex Mono", Consolas, monospace; font-size: 0.85em; }}
    a {{ color: var(--accent); }}
    .actions {{
      margin-top: 0.75rem;
      display: flex;
      gap: 0.75rem;
      flex-wrap: wrap;
      align-items: center;
    }}
    button {{
      background: transparent;
      color: var(--text);
      border: 1px solid var(--line);
      padding: 0.4rem 0.75rem;
      cursor: pointer;
      font: inherit;
    }}
    button:hover:not(:disabled) {{ border-color: var(--accent); color: var(--accent); }}
    button:disabled {{ opacity: 0.55; cursor: wait; }}
    #worker-result {{
      display: none;
      margin-top: 0.85rem;
      padding: 0.75rem 0.85rem;
      border: 1px solid var(--line);
      background: var(--panel);
      font-family: "IBM Plex Mono", Consolas, monospace;
      font-size: 0.88rem;
      white-space: pre-wrap;
    }}
    #worker-result.is-visible {{ display: block; }}
    #worker-result.is-ok {{ border-color: var(--ok); }}
    #worker-result.is-bad {{ border-color: var(--bad); color: var(--bad); }}
    @media (max-width: 720px) {{
      .muted-inline {{ display: none; }}
    }}
  </style>
</head>
<body>
  <header class="chrome">
    <div class="chrome-brand">
      <h1>issue-fix-bot</h1>
      <p class="sub">自动修复控制台 · v{html.escape(snapshot.version)} ·
        {_format_display_time(snapshot.generated_at)} ·
        操作者 <code>{html.escape(operator_label)}</code></p>
    </div>
    <div class="chrome-actions">
      <a href="/api/status">状态接口</a>
      <button type="button" id="refresh">刷新</button>
    </div>
  </header>
  <main>
    <section aria-label="修复概览" style="border-top:none;padding-top:0;margin-top:0">
      <h2>修复概览</h2>
      <p class="section-lead">一眼看修复是否在跑、是否堵住、钱是否触顶。</p>
      <div class="pulse">{"".join(pulse_bits)}</div>
      <p class="sub">仓库根目录：<code>{html.escape(snapshot.repo_root)}</code>
        · 队列 {queue_on}
        · 并发 {queue.get("running")} / {queue.get("max_inflight")}</p>
    </section>

    <section>
      <h2>修复任务</h2>
      <p class="section-lead">每一次自动修复 / 说明 / 评审任务。</p>
      <table>
        <thead>
          <tr>
            <th>任务</th><th>仓库</th><th>Issue</th><th>模式</th>
            <th>状态</th><th>重试</th><th>更新时间</th><th>备注</th>
          </tr>
        </thead>
        <tbody>
          {"".join(job_rows)}
        </tbody>
      </table>
      <div class="actions">
        <button type="button" id="worker-once">推进一次</button>
      </div>
      <div id="worker-result" role="status" aria-live="polite"></div>
    </section>

    <section>
      <h2>仓库覆盖</h2>
      <p class="section-lead">哪些仓库启用了自动修复，以及今日花费。</p>
      {"".join(coverage_block)}
    </section>
  </main>
  <script>
    document.getElementById("refresh").onclick = () => location.reload();
    const workerBtn = document.getElementById("worker-once");
    const resultEl = document.getElementById("worker-result");
    workerBtn.onclick = async () => {{
      workerBtn.disabled = true;
      workerBtn.textContent = "推进中…";
      resultEl.className = "is-visible";
      resultEl.textContent = "请求中…";
      try {{
        const res = await fetch("/api/queue/worker-once", {{
          method: "POST",
          credentials: "same-origin"
        }});
        const data = await res.json();
        if (!res.ok) {{
          resultEl.className = "is-visible is-bad";
          resultEl.textContent = data.error || ("请求失败 HTTP " + res.status);
          return;
        }}
        resultEl.className = "is-visible is-ok";
        resultEl.textContent = "已处理：" + data.processed
          + (data.operator ? (" · 操作者：" + data.operator) : "");
        setTimeout(() => location.reload(), 600);
      }} catch (err) {{
        resultEl.className = "is-visible is-bad";
        resultEl.textContent = String(err);
      }} finally {{
        workerBtn.disabled = false;
        workerBtn.textContent = "推进一次";
      }}
    }};
  </script>
</body>
</html>
"""


def resolve_frontend_dist(repo_root: Path) -> Path | None:
    candidates = [
        Path(repo_root).resolve() / "frontend" / "dist",
        Path(__file__).resolve().parent.parent / "frontend" / "dist",
    ]
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return None


def render_spa_index(dist: Path, *, basename: str = "") -> bytes:
    """Serve built SPA index with optional mount basename for controlplane tenants."""
    html_text = (dist / "index.html").read_text(encoding="utf-8")
    base = basename.rstrip("/")
    snippet = (
        f"<script>window.__IFB_BASENAME__={json.dumps(base)};</script>"
        if base
        else "<script>window.__IFB_BASENAME__='';</script>"
    )
    if "<head>" in html_text:
        html_text = html_text.replace("<head>", f"<head>\n    {snippet}", 1)
    else:
        html_text = snippet + html_text
    if base:
        html_text = html_text.replace('href="/assets/', f'href="{base}/assets/')
        html_text = html_text.replace('src="/assets/', f'src="{base}/assets/')
        html_text = html_text.replace('href="/favicon', f'href="{base}/favicon')
    return html_text.encode("utf-8")


def try_serve_frontend_file(dist: Path, request_path: str) -> tuple[bytes, str] | None:
    """Return (body, content_type) for a static file under dist, or None."""
    rel = unquote(request_path.lstrip("/"))
    if not rel or rel.endswith("/"):
        return None
    candidate = (dist / rel).resolve()
    try:
        candidate.relative_to(dist.resolve())
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    return candidate.read_bytes(), _content_type_for(candidate)


def _content_type_for(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed:
        return guessed
    if path.suffix == ".js":
        return "application/javascript; charset=utf-8"
    if path.suffix == ".css":
        return "text/css; charset=utf-8"
    if path.suffix == ".svg":
        return "image/svg+xml"
    return "application/octet-stream"


# Console-owned APIs stay local; everything else under /api/ goes to the platform.
_CONSOLE_ONLY_API_PREFIXES = (
    "/api/status",
    "/api/queue/",
)


class ConsoleRequestHandler(BaseHTTPRequestHandler):
    repo_root: Path = Path(".")
    fleet_path: Path | None = None
    include_costs: bool = True
    auth: AuthDirectory | None = None
    frontend_dist: Path | None = None
    platform_settings = None
    platform_store = None

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        import logging

        logging.getLogger("issue_fix_bot.console").info(
            "%s - %s", self.address_string(), format % args
        )

    def _snapshot(self) -> ConsoleSnapshot:
        return build_console_snapshot(
            repo_root=self.repo_root,
            fleet_path=self.fleet_path,
            include_costs=self.include_costs,
        )

    def _platform_enabled(self) -> bool:
        return self.platform_settings is not None and self.platform_store is not None

    def _is_platform_path(self, path: str) -> bool:
        if not path.startswith("/api/"):
            return False
        for prefix in _CONSOLE_ONLY_API_PREFIXES:
            if path == prefix.rstrip("/") or path.startswith(prefix):
                return False
        return True

    def _dispatch_platform(self, method: str) -> bool:
        if not self._platform_enabled():
            return False
        path = urlparse(self.path).path
        if not self._is_platform_path(path):
            return False
        length = int(self.headers.get("Content-Length") or "0")
        body = (
            self.rfile.read(length)
            if length > 0 and method in {"POST", "PUT", "PATCH"}
            else b""
        )
        from issue_fix_bot.platform.http_api import handle_platform_request

        response = handle_platform_request(
            method=method,
            path=self.path,
            headers={key: value for key, value in self.headers.items()},
            body=body,
            settings=self.platform_settings,
            store=self.platform_store,
            repo_root=self.repo_root,
        )
        if response is None:
            return False
        if response.redirect_to:
            headers = {"Location": response.redirect_to}
            if response.headers:
                headers.update(response.headers)
            self._send(response.status, b"", "text/plain; charset=utf-8", extra_headers=headers)
            return True
        self._send(
            response.status,
            response.body,
            response.content_type,
            extra_headers=response.headers,
        )
        return True

    def _platform_status_block(self, headers: dict[str, str]) -> dict:
        if not self._platform_enabled():
            return {"enabled": False}
        from issue_fix_bot.platform.http_api import platform_me_payload, resolve_context

        ctx = resolve_context(
            settings=self.platform_settings,
            store=self.platform_store,
            headers=headers,
        )
        return {"enabled": True, **platform_me_payload(ctx)}

    def _send(
        self,
        code: int,
        body: bytes,
        content_type: str,
        *,
        extra_headers: dict[str, str] | None = None,
        cache_control: str = "no-store",
    ) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _authorize(self) -> str | None:
        headers = {key: value for key, value in self.headers.items()}
        operator = authenticate_request(headers, self.auth)
        if operator is None:
            body = b'{"error":"unauthorized"}\n'
            self._send(
                401,
                body,
                "application/json; charset=utf-8",
                extra_headers=unauthorized_headers(),
            )
            return None
        return operator

    def _serve_spa_or_fallback(self, operator: str) -> None:
        dist = self.frontend_dist
        if dist is not None:
            self._send(200, render_spa_index(dist), "text/html; charset=utf-8")
            return
        html_body = render_console_html(self._snapshot(), operator=operator).encode("utf-8")
        self._send(200, html_body, "text/html; charset=utf-8")

    def _try_serve_static(self, path: str) -> bool:
        dist = self.frontend_dist
        if dist is None:
            return False
        served = try_serve_frontend_file(dist, path)
        if served is None:
            return False
        body, content_type = served
        cache = "public, max-age=31536000, immutable" if "/assets/" in path else "no-store"
        self._send(200, body, content_type, cache_control=cache)
        return True

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in {"/health", "/healthz", "/ready"}:
            from issue_fix_bot.platform.health import build_health_report
            from urllib.parse import parse_qs

            qs = parse_qs(urlparse(self.path).query)
            deep = path == "/ready" or (qs.get("deep") or ["0"])[0] in {
                "1",
                "true",
                "yes",
            }
            report = build_health_report(
                settings=self.platform_settings if self._platform_enabled() else None,
                store=self.platform_store if self._platform_enabled() else None,
                repo_root=self.repo_root,
                deep=deep,
            )
            # /health stays 200 when degraded so liveness probes stay green;
            # /ready uses readiness http_status (503 when not_ready).
            status_code = report.http_status if path == "/ready" else (
                200 if report.ok or report.status == "degraded" else report.http_status
            )
            if path == "/health" and not deep:
                # Keep the lightweight probe small for BT/nginx.
                light = {
                    "ok": report.payload.get("ok", True),
                    "status": report.payload.get("status"),
                    "setup_ready": report.payload.get("setup_ready"),
                    "admin_initialized": report.payload.get("admin_initialized"),
                    "version": report.payload.get("version"),
                }
                body = light
            else:
                body = report.payload
            self._send(
                status_code,
                (json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if self._dispatch_platform("GET"):
            return
        headers = {key: value for key, value in self.headers.items()}
        if path == "/api/status":
            platform_block = self._platform_status_block(headers)
            platform_user = bool(platform_block.get("authenticated"))
            operator = authenticate_request(headers, self.auth)
            if operator is None and not platform_user:
                self._send(
                    401,
                    b'{"error":"unauthorized"}\n',
                    "application/json; charset=utf-8",
                    extra_headers=unauthorized_headers(),
                )
                return
            payload = {
                **self._snapshot().to_dict(),
                "operator": operator
                or (platform_block.get("user") or {}).get("login")
                or "anonymous",
                "platform": platform_block,
            }
            self._send(
                200,
                json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        # 平台开启时允许匿名打开 SPA（登录/引导）与静态资源
        if self._platform_enabled() and (
            path == "/"
            or path == "/index.html"
            or not path.startswith("/api/")
            or path.startswith("/assets/")
        ):
            if self._try_serve_static(path):
                return
            if not path.startswith("/api/"):
                self._serve_spa_or_fallback("anonymous")
                return
        operator = self._authorize()
        if operator is None:
            return
        if self._try_serve_static(path):
            return
        if path == "/" or path == "/index.html" or not path.startswith("/api/"):
            self._serve_spa_or_fallback(operator)
            return
        self.send_error(404)

    def do_PUT(self) -> None:  # noqa: N802
        if self._dispatch_platform("PUT"):
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        if self._dispatch_platform("POST"):
            return
        path = urlparse(self.path).path
        if path == "/api/queue/worker-once":
            operator = self._authorize()
            if operator is None:
                return
            from issue_fix_bot.queue import run_worker

            processed = run_worker(
                repo_root=self.repo_root,
                fleet_path=self.fleet_path,
                once=True,
            )
            body = json.dumps(
                {"ok": True, "processed": processed, "operator": operator}
            ).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path == "/api/queue/drain-pending":
            operator = self._authorize()
            if operator is None:
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._send(
                    400,
                    b'{"error":"invalid_json"}\n',
                    "application/json; charset=utf-8",
                )
                return
            if not isinstance(payload, dict):
                payload = {}
            include_failed = bool(payload.get("include_failed", True))
            from issue_fix_bot.queue import drain_pending_jobs

            result = drain_pending_jobs(
                repo_root=self.repo_root,
                fleet_path=self.fleet_path,
                include_failed=include_failed,
                reason=str(payload.get("reason") or "drained by operator"),
            )
            result["operator"] = operator
            self._send(
                200,
                (json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        if path == "/api/queue/reclaim-stale":
            operator = self._authorize()
            if operator is None:
                return
            from issue_fix_bot.platform.recovery import sync_jobs_to_platform
            from issue_fix_bot.queue import create_job_queue, load_queue_settings
            from issue_fix_bot.sandbox_lease import reclaim_expired_sandbox_leases

            q = create_job_queue(
                load_queue_settings(repo_root=self.repo_root, fleet_path=self.fleet_path)
            )
            jobs = q.reclaim_expired_leases()
            synced = sync_jobs_to_platform(jobs, repo_root=self.repo_root)
            sandboxes = reclaim_expired_sandbox_leases(self.repo_root)
            body = {
                "ok": True,
                "reclaimed_jobs": len(jobs),
                "job_ids": [job.id for job in jobs],
                "synced_task_ids": synced,
                "reclaimed_sandboxes": len(sandboxes),
                "operator": operator,
            }
            self._send(
                200,
                (json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        self.send_error(404)


def serve_console(
    *,
    host: str,
    port: int,
    repo_root: Path,
    fleet_path: Path | None = None,
    include_costs: bool = True,
    auth: AuthDirectory | None = None,
) -> ThreadingHTTPServer:
    class BoundHandler(ConsoleRequestHandler):
        pass

    BoundHandler.repo_root = repo_root
    BoundHandler.fleet_path = fleet_path
    BoundHandler.include_costs = include_costs
    BoundHandler.auth = auth
    BoundHandler.frontend_dist = resolve_frontend_dist(repo_root)
    from issue_fix_bot.platform.bootstrap import create_platform

    settings, store = create_platform(repo_root=repo_root)
    BoundHandler.platform_settings = settings
    BoundHandler.platform_store = store
    return ThreadingHTTPServer((host, port), BoundHandler)
