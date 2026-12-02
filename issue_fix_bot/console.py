from __future__ import annotations

import html
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from issue_fix_bot import __version__
from issue_fix_bot.auth import AuthDirectory, authenticate_request, unauthorized_headers
from issue_fix_bot.cost import format_usd
from issue_fix_bot.dispatch import FleetStatusReport, collect_fleet_status
from issue_fix_bot.queue import QueueJob, create_job_queue, load_queue_settings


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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _job_to_dict(job: QueueJob) -> dict[str, Any]:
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
            "pending": stats.pending,
            "running": stats.running,
            "succeeded": stats.succeeded,
            "failed": stats.failed,
            "dead": stats.dead,
        },
        jobs=[_job_to_dict(job) for job in jobs],
    )


def render_console_html(snapshot: ConsoleSnapshot, *, operator: str | None = None) -> str:
    def money(value: float | None) -> str:
        if value is None:
            return "—"
        return format_usd(value)

    fleet_block: list[str] = []
    if snapshot.fleet_error:
        fleet_block.append(f'<p class="err">{html.escape(snapshot.fleet_error)}</p>')
    elif snapshot.fleet:
        fleet = snapshot.fleet
        over = " <span class='warn'>OVER LIMIT</span>" if fleet.get("fleet_daily_cost_over") else ""
        fleet_block.append("<dl class='meta'>")
        fleet_block.append(
            f"<dt>path</dt><dd>{html.escape(str(fleet.get('fleet_path') or '(none)'))}</dd>"
        )
        fleet_block.append(
            f"<dt>repos</dt><dd>{fleet['enabled_count']} enabled / "
            f"{fleet['disabled_count']} disabled</dd>"
        )
        fleet_block.append(
            f"<dt>daily cost</dt><dd>{money(fleet.get('fleet_daily_cost_usd'))}"
            + (
                f" / {money(fleet.get('fleet_daily_cost_limit'))}"
                if fleet.get("fleet_daily_cost_limit") is not None
                else ""
            )
            + over
            + "</dd>"
        )
        fleet_block.append("</dl>")
        fleet_block.append("<table><thead><tr>")
        for head in ("repository", "visibility", "fleet", "daily", "limit"):
            fleet_block.append(f"<th>{head}</th>")
        fleet_block.append("</tr></thead><tbody>")
        for row in fleet.get("repositories") or []:
            visibility = "private" if row.get("private") else "public"
            state = "enabled" if row.get("enabled") else "disabled"
            cost = money(row.get("daily_cost_usd"))
            if row.get("cost_error"):
                cost = "error"
            fleet_block.append(
                "<tr>"
                f"<td>{html.escape(row.get('repository') or '')}</td>"
                f"<td>{visibility}</td>"
                f"<td class='{state}'>{state}</td>"
                f"<td>{cost}</td>"
                f"<td>{money(row.get('daily_cost_limit'))}</td>"
                "</tr>"
            )
            if row.get("disabled_reason") or row.get("cost_error"):
                note = row.get("disabled_reason") or row.get("cost_error") or ""
                fleet_block.append(
                    f"<tr class='note'><td colspan='5'>{html.escape(str(note))}</td></tr>"
                )
        fleet_block.append("</tbody></table>")
    else:
        fleet_block.append("<p>No fleet data.</p>")

    queue = snapshot.queue
    job_rows: list[str] = []
    for job in snapshot.jobs:
        job_rows.append(
            "<tr>"
            f"<td><code>{html.escape(job['id'][:8])}</code></td>"
            f"<td>{html.escape(job.get('repository') or '')}</td>"
            f"<td class='st-{html.escape(job.get('status') or '')}'>"
            f"{html.escape(job.get('status') or '')}</td>"
            f"<td>{job.get('attempts')}/{job.get('max_attempts')}</td>"
            f"<td>{html.escape(job.get('updated_at') or '')}</td>"
            f"<td>{html.escape(job.get('reason') or job.get('last_error') or '')}</td>"
            "</tr>"
        )
    if not job_rows:
        job_rows.append("<tr><td colspan='6'>No queue jobs yet.</td></tr>")

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>issue-fix-bot console</title>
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
    main {{ max-width: 1100px; margin: 0 auto; padding: 2rem 1.25rem 3rem; }}
    header {{ margin-bottom: 1.75rem; }}
    h1 {{
      margin: 0 0 0.35rem;
      font: 600 1.75rem/1.2 "IBM Plex Sans", "Segoe UI", sans-serif;
      letter-spacing: -0.02em;
    }}
    .sub {{ color: var(--muted); }}
    section {{
      margin-top: 1.5rem;
      padding-top: 1.25rem;
      border-top: 1px solid var(--line);
    }}
    h2 {{ margin: 0 0 0.75rem; font-size: 1.05rem; font-weight: 600; }}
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
    .actions {{ margin-top: 0.75rem; display: flex; gap: 0.75rem; flex-wrap: wrap; }}
    button {{
      background: transparent;
      color: var(--text);
      border: 1px solid var(--line);
      padding: 0.4rem 0.75rem;
      cursor: pointer;
      font: inherit;
    }}
    button:hover {{ border-color: var(--accent); color: var(--accent); }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>issue-fix-bot</h1>
      <p class="sub">local operator console · v{html.escape(snapshot.version)} ·
        generated {html.escape(snapshot.generated_at)}</p>
      <p class="sub">repo root: <code>{html.escape(snapshot.repo_root)}</code></p>
      <p class="sub">operator: <code>{html.escape(operator or "anonymous")}</code></p>
    </header>

    <section>
      <h2>Fleet</h2>
      {"".join(fleet_block)}
    </section>

    <section>
      <h2>Queue</h2>
      <dl class="meta">
        <dt>enabled</dt><dd>{str(queue.get("enabled")).lower()}</dd>
        <dt>backend</dt><dd>{html.escape(str(queue.get("backend") or "file"))}</dd>
        <dt>location</dt>
        <dd><code>{html.escape(str(queue.get("location") or queue.get("directory")))}</code></dd>
        <dt>inflight</dt><dd>{queue.get("running")} / {queue.get("max_inflight")}</dd>
        <dt>counts</dt>
        <dd>pending={queue.get("pending")} running={queue.get("running")}
          succeeded={queue.get("succeeded")} failed={queue.get("failed")}
          dead={queue.get("dead")}</dd>
      </dl>
      <table>
        <thead>
          <tr>
            <th>job</th><th>repository</th><th>status</th>
            <th>attempts</th><th>updated</th><th>note</th>
          </tr>
        </thead>
        <tbody>
          {"".join(job_rows)}
        </tbody>
      </table>
      <div class="actions">
        <button type="button" id="refresh">Refresh</button>
        <button type="button" id="worker-once">Run worker once</button>
        <a href="/api/status">/api/status</a>
      </div>
    </section>
  </main>
  <script>
    document.getElementById("refresh").onclick = () => location.reload();
    document.getElementById("worker-once").onclick = async () => {{
      const res = await fetch("/api/queue/worker-once", {{
        method: "POST",
        credentials: "same-origin"
      }});
      const data = await res.json();
      alert(JSON.stringify(data));
      location.reload();
    }};
  </script>
</body>
</html>
"""


class ConsoleRequestHandler(BaseHTTPRequestHandler):
    repo_root: Path = Path(".")
    fleet_path: Path | None = None
    include_costs: bool = True
    auth: AuthDirectory | None = None

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        print(f"console: {self.address_string()} - {format % args}")

    def _snapshot(self) -> ConsoleSnapshot:
        return build_console_snapshot(
            repo_root=self.repo_root,
            fleet_path=self.fleet_path,
            include_costs=self.include_costs,
        )

    def _send(
        self,
        code: int,
        body: bytes,
        content_type: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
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

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in {"/health", "/healthz"}:
            self._send(200, b'{"ok":true}\n', "application/json; charset=utf-8")
            return
        operator = self._authorize()
        if operator is None:
            return
        if path in {"/", "/index.html"}:
            html_body = render_console_html(self._snapshot(), operator=operator).encode("utf-8")
            self._send(200, html_body, "text/html; charset=utf-8")
            return
        if path == "/api/status":
            payload = {
                **self._snapshot().to_dict(),
                "operator": operator,
            }
            self._send(
                200,
                json.dumps(payload, indent=2).encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path != "/api/queue/worker-once":
            self.send_error(404)
            return
        operator = self._authorize()
        if operator is None:
            return
        from issue_fix_bot.queue import run_worker

        processed = run_worker(
            repo_root=self.repo_root,
            fleet_path=self.fleet_path,
            once=True,
        )
        body = json.dumps({"ok": True, "processed": processed, "operator": operator}).encode(
            "utf-8"
        )
        self._send(200, body, "application/json; charset=utf-8")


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
    return ThreadingHTTPServer((host, port), BoundHandler)
