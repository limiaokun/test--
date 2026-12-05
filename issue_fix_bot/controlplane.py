from __future__ import annotations

import html
import json
import os
import re
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from issue_fix_bot import __version__
from issue_fix_bot.auth import AuthDirectory, authenticate_request, unauthorized_headers
from issue_fix_bot.console import (
    build_console_snapshot,
    render_console_html,
    render_spa_index,
    resolve_frontend_dist,
    try_serve_frontend_file,
)
from issue_fix_bot.platform.bootstrap import create_platform
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.queue import enqueue_webhook_decision, load_queue_settings, run_worker
from issue_fix_bot.webhook import handle_webhook_delivery

_TENANT_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?$")


class TenantConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    webhook_secret_env: str
    fleet: str | None = None
    repo_root: str = "."
    app_id_env: str | None = None
    app_private_key_env: str | None = None
    github_token_env: str | None = None
    include_costs: bool = True

    @field_validator("webhook_secret_env", "app_id_env", "app_private_key_env", "github_token_env")
    @classmethod
    def env_names_must_be_identifiers(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cleaned):
            raise ValueError(f"invalid env var name: {value!r}")
        return cleaned


class OperatorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_env: str

    @field_validator("token_env")
    @classmethod
    def token_env_must_be_identifier(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cleaned):
            raise ValueError(f"invalid env var name: {value!r}")
        return cleaned


class ControlPlaneConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = Field(default=8787, ge=0, le=65535)  # 0 = ephemeral (tests / local)
    worker_poll_interval: float = Field(default=1.0, ge=0.1, le=60)
    operators: dict[str, OperatorConfig] = Field(default_factory=dict)
    tenants: dict[str, TenantConfig]

    @field_validator("operators")
    @classmethod
    def operator_ids_must_be_slugs(
        cls, value: dict[str, OperatorConfig]
    ) -> dict[str, OperatorConfig]:
        normalized: dict[str, OperatorConfig] = {}
        for key, cfg in value.items():
            name = key.strip().lower()
            if not re.fullmatch(r"^[a-z0-9]([a-z0-9_-]{0,62}[a-z0-9])?$", name):
                raise ValueError(f"operator id must be a slug, got {key!r}")
            normalized[name] = cfg
        return normalized

    @field_validator("tenants")
    @classmethod
    def tenants_must_be_non_empty(cls, value: dict[str, TenantConfig]) -> dict[str, TenantConfig]:
        if not value:
            raise ValueError("tenants must contain at least one entry")
        normalized: dict[str, TenantConfig] = {}
        for key, cfg in value.items():
            name = key.strip().lower()
            if not _TENANT_RE.fullmatch(name):
                raise ValueError(f"tenant id must be lowercase slug (a-z0-9-), got {key!r}")
            normalized[name] = cfg
        return normalized


@dataclass(frozen=True)
class TenantRuntime:
    id: str
    webhook_secret: str
    repo_root: Path
    fleet_path: Path | None
    token_env: dict[str, str]
    include_costs: bool


def load_controlplane_config(path: Path) -> ControlPlaneConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"control plane config must be a YAML mapping: {path}")
    return ControlPlaneConfig.model_validate(data)


def _require_env(name: str, source: dict[str, str]) -> str:
    value = (source.get(name) or "").strip()
    if not value:
        raise RuntimeError(f"environment variable {name} is required but empty")
    return value


def build_tenant_runtime(
    tenant_id: str,
    config: TenantConfig,
    *,
    base_dir: Path,
    env: dict[str, str] | None = None,
) -> TenantRuntime:
    source = dict(os.environ if env is None else env)
    secret = _require_env(config.webhook_secret_env, source)
    repo_root = Path(config.repo_root)
    if not repo_root.is_absolute():
        repo_root = (base_dir / repo_root).resolve()
    fleet_path = None
    if config.fleet:
        fleet_path = Path(config.fleet)
        if not fleet_path.is_absolute():
            fleet_path = (base_dir / fleet_path).resolve()

    token_env: dict[str, str] = {}
    if config.github_token_env:
        token_env["GITHUB_TOKEN"] = _require_env(config.github_token_env, source)
    if config.app_id_env:
        token_env["ISSUE_FIX_BOT_APP_ID"] = _require_env(config.app_id_env, source)
    if config.app_private_key_env:
        token_env["ISSUE_FIX_BOT_APP_PRIVATE_KEY"] = _require_env(
            config.app_private_key_env, source
        )
    # Fall back to process env for token resolution if tenant did not override.
    for key in (
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "ISSUE_FIX_BOT_APP_ID",
        "ISSUE_FIX_BOT_APP_PRIVATE_KEY",
        "ISSUE_FIX_BOT_APP_INSTALLATION_ID",
        "GITHUB_REPOSITORY",
    ):
        if key not in token_env and source.get(key):
            token_env[key] = source[key]

    return TenantRuntime(
        id=tenant_id,
        webhook_secret=secret,
        repo_root=repo_root,
        fleet_path=fleet_path,
        token_env=token_env,
        include_costs=config.include_costs,
    )


def resolve_tenants(
    config: ControlPlaneConfig,
    *,
    base_dir: Path,
    env: dict[str, str] | None = None,
) -> dict[str, TenantRuntime]:
    return {
        tenant_id: build_tenant_runtime(tenant_id, tenant_cfg, base_dir=base_dir, env=env)
        for tenant_id, tenant_cfg in config.tenants.items()
    }


def resolve_operators(
    config: ControlPlaneConfig,
    *,
    env: dict[str, str] | None = None,
) -> AuthDirectory:
    mapping = {name: cfg.token_env for name, cfg in config.operators.items()}
    if not mapping:
        return AuthDirectory({})
    return AuthDirectory.from_env_map(mapping, env=env)


def handle_tenant_webhook(
    tenant: TenantRuntime,
    *,
    body: bytes,
    headers: dict[str, str],
    dry_run: bool = False,
) -> dict[str, Any]:
    decision = handle_webhook_delivery(
        secret=tenant.webhook_secret,
        body=body,
        headers=headers,
        repo_root=tenant.repo_root,
        probe_source=f"controlplane:{tenant.id}",
    )
    if not decision.should_dispatch:
        return {
            "ok": True,
            "tenant": tenant.id,
            "should_dispatch": False,
            "queued": False,
            "dispatched": False,
            "reason": decision.reason,
            "repository": decision.repository,
            "delivery_id": decision.delivery_id,
        }

    settings = load_queue_settings(repo_root=tenant.repo_root, fleet_path=tenant.fleet_path)
    if settings.enabled and not dry_run:
        try:
            job = enqueue_webhook_decision(
                decision,
                repo_root=tenant.repo_root,
                fleet_path=tenant.fleet_path,
            )
        except PermissionError as exc:
            return {
                "ok": True,
                "tenant": tenant.id,
                "should_dispatch": True,
                "queued": False,
                "dispatched": False,
                "reason": str(exc),
                "repository": decision.repository,
                "delivery_id": decision.delivery_id,
            }
        return {
            "ok": True,
            "tenant": tenant.id,
            "should_dispatch": True,
            "queued": True,
            "dispatched": False,
            "job_id": None if job is None else job.id,
            "reason": "queued" if job else decision.reason,
            "repository": decision.repository,
            "delivery_id": decision.delivery_id,
        }

    from issue_fix_bot.dispatch import execute_dispatch

    result = execute_dispatch(
        decision,
        repo_root=tenant.repo_root,
        fleet_path=tenant.fleet_path,
        dry_run=dry_run,
        token_env=tenant.token_env,
    )
    return {
        "ok": True,
        "tenant": tenant.id,
        "should_dispatch": True,
        "queued": False,
        "dispatched": result.dispatched,
        "reason": result.reason,
        "repository": result.repository,
        "delivery_id": decision.delivery_id,
        "dry_run": result.dry_run,
    }


def render_tenant_index(tenants: dict[str, TenantRuntime]) -> str:
    rows = []
    for tenant_id in sorted(tenants):
        rows.append(
            "<tr>"
            f"<td><code>{html.escape(tenant_id)}</code></td>"
            f"<td><a href='/t/{html.escape(tenant_id)}/dashboard'>控制台</a></td>"
            f"<td><code>/t/{html.escape(tenant_id)}/webhook</code></td>"
            "</tr>"
        )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>issue-fix-bot control plane</title>
  <style>
    body {{
      margin: 0;
      font: 15px/1.5 "IBM Plex Sans", "Segoe UI", sans-serif;
      background: #0f1419;
      color: #e7ecf1;
    }}
    main {{ max-width: 840px; margin: 0 auto; padding: 2rem 1.25rem; }}
    h1 {{ margin: 0 0 0.4rem; font-size: 1.6rem; }}
    .sub {{ color: #8b9aab; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 1.25rem; }}
    th, td {{
      text-align: left;
      padding: 0.5rem 0.35rem;
      border-bottom: 1px solid #2a3441;
    }}
    a {{ color: #4f8fbf; }}
    code {{ font-family: "IBM Plex Mono", Consolas, monospace; font-size: 0.85em; }}
  </style>
</head>
<body>
  <main>
    <h1>issue-fix-bot control plane</h1>
    <p class="sub">多租户 Webhook + 控制台 · v{html.escape(__version__)}</p>
    <table>
      <thead><tr><th>租户</th><th>控制台</th><th>Webhook</th></tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
  </main>
</body>
</html>
"""


_PLATFORM_PREFIXES = (
    "/api/auth/",
    "/api/github/",
    "/api/repositories",
    "/api/tasks",
    "/api/settings",
    "/api/overview",
    "/api/audit-logs",
)


class ControlPlaneHandler(BaseHTTPRequestHandler):
    tenants: dict[str, TenantRuntime] = {}
    auth: AuthDirectory | None = None
    platform_settings = None
    platform_store = None
    platform_repo_root: Path | None = None

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        print(f"controlplane: {self.address_string()} - {format % args}")

    def _platform_enabled(self) -> bool:
        return self.platform_settings is not None and self.platform_store is not None

    def _is_platform_path(self, path: str) -> bool:
        return any(path == p or path.startswith(p) for p in _PLATFORM_PREFIXES)

    def _dispatch_platform(self, method: str, remainder_with_query: str) -> bool:
        if not self._platform_enabled():
            return False
        parsed = urlparse(remainder_with_query)
        if not self._is_platform_path(parsed.path):
            return False
        length = int(self.headers.get("Content-Length") or "0")
        body = (
            self.rfile.read(length)
            if length > 0 and method in {"POST", "PUT", "PATCH"}
            else b""
        )
        response = handle_platform_request(
            method=method,
            path=remainder_with_query,
            headers={key: value for key, value in self.headers.items()},
            body=body,
            settings=self.platform_settings,
            store=self.platform_store,
            repo_root=self.platform_repo_root,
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

    def _authorize_console(self) -> str | None:
        headers = {key: value for key, value in self.headers.items()}
        operator = authenticate_request(headers, self.auth)
        if operator is None:
            self._send(
                401,
                b'{"error":"unauthorized"}\n',
                "application/json; charset=utf-8",
                extra_headers=unauthorized_headers(),
            )
            return None
        return operator

    def _parse_tenant_path(self) -> tuple[str | None, str]:
        path = urlparse(self.path).path
        if path in {"/", "/index.html"}:
            return None, "/"
        if path in {"/health", "/healthz"}:
            return None, "/health"
        parts = [part for part in path.split("/") if part]
        if len(parts) >= 2 and parts[0] == "t":
            tenant_id = parts[1].lower()
            remainder = "/" + "/".join(parts[2:]) if len(parts) > 2 else "/"
            return tenant_id, remainder
        return None, path

    def do_GET(self) -> None:  # noqa: N802
        tenant_id, remainder = self._parse_tenant_path()
        if tenant_id is None and remainder == "/health":
            self._send(200, b'{"ok":true}\n', "application/json; charset=utf-8")
            return
        if tenant_id is None and remainder == "/":
            operator = self._authorize_console()
            if operator is None:
                return
            body = render_tenant_index(self.tenants).encode("utf-8")
            self._send(200, body, "text/html; charset=utf-8")
            return
        if tenant_id is None:
            self.send_error(404)
            return
        tenant = self.tenants.get(tenant_id)
        if tenant is None:
            self.send_error(404, "unknown tenant")
            return

        query = urlparse(self.path).query
        remainder_q = remainder + (f"?{query}" if query else "")
        if self._dispatch_platform("GET", remainder_q):
            return

        dist = resolve_frontend_dist(tenant.repo_root)
        basename = f"/t/{tenant_id}"
        headers = {key: value for key, value in self.headers.items()}

        if remainder == "/api/status":
            platform_block = {"enabled": False, "authenticated": False}
            if self._platform_enabled():
                from issue_fix_bot.platform.http_api import platform_me_payload, resolve_context

                ctx = resolve_context(
                    headers=headers,
                    settings=self.platform_settings,
                    store=self.platform_store,
                )
                platform_block = {"enabled": True, **platform_me_payload(ctx)}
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
            snapshot = build_console_snapshot(
                repo_root=tenant.repo_root,
                fleet_path=tenant.fleet_path,
                include_costs=tenant.include_costs,
            )
            payload = {
                **snapshot.to_dict(),
                "tenant": tenant_id,
                "operator": operator
                or (platform_block.get("user") or {}).get("login")
                or "anonymous",
                "platform": platform_block,
            }
            self._send(
                200,
                (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return

        if self._platform_enabled() and (
            remainder.startswith("/assets/")
            or remainder.startswith("/favicon")
            or not remainder.startswith("/api/")
        ):
            if remainder.startswith("/assets/") or remainder.startswith("/favicon"):
                if dist is not None:
                    served = try_serve_frontend_file(dist, remainder)
                    if served is not None:
                        body, content_type = served
                        self._send(200, body, content_type)
                        return
                self.send_error(404)
                return
            if dist is not None:
                self._send(
                    200,
                    render_spa_index(dist, basename=basename),
                    "text/html; charset=utf-8",
                )
                return

        operator = self._authorize_console()
        if operator is None:
            return

        if remainder.startswith("/assets/") or remainder.startswith("/favicon"):
            if dist is not None:
                served = try_serve_frontend_file(dist, remainder)
                if served is not None:
                    body, content_type = served
                    self._send(200, body, content_type)
                    return
            self.send_error(404)
            return

        if dist is not None:
            self._send(
                200,
                render_spa_index(dist, basename=basename),
                "text/html; charset=utf-8",
            )
            return

        snapshot = build_console_snapshot(
            repo_root=tenant.repo_root,
            fleet_path=tenant.fleet_path,
            include_costs=tenant.include_costs,
        )
        page = (
            render_console_html(snapshot, operator=operator)
            .replace(
                'href="/api/status"',
                f'href="/t/{tenant_id}/api/status"',
            )
            .replace(
                'fetch("/api/queue/worker-once"',
                f'fetch("/t/{tenant_id}/api/queue/worker-once"',
            )
        )
        tenant_title = (
            "<h1>issue-fix-bot "
            "<span style='color:#8b9aab'>/ "
            + html.escape(tenant_id)
            + "</span></h1>"
        )
        page = page.replace("<h1>issue-fix-bot</h1>", tenant_title)
        self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

    def do_PUT(self) -> None:  # noqa: N802
        tenant_id, remainder = self._parse_tenant_path()
        if tenant_id is None:
            # Platform settings live on console-style paths too
            query = urlparse(self.path).query
            path = urlparse(self.path).path
            remainder_q = path + (f"?{query}" if query else "")
            if self._dispatch_platform("PUT", remainder_q):
                return
            self.send_error(404)
            return
        query = urlparse(self.path).query
        remainder_q = remainder + (f"?{query}" if query else "")
        if self._dispatch_platform("PUT", remainder_q):
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        tenant_id, remainder = self._parse_tenant_path()
        if tenant_id is None:
            self.send_error(404)
            return
        tenant = self.tenants.get(tenant_id)
        if tenant is None:
            self.send_error(404, "unknown tenant")
            return

        query = urlparse(self.path).query
        remainder_q = remainder + (f"?{query}" if query else "")
        if self._dispatch_platform("POST", remainder_q):
            return

        if remainder in {"/webhook", "/github/webhook"}:
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length) if length > 0 else b""
            headers = {key: value for key, value in self.headers.items()}
            try:
                payload = handle_tenant_webhook(tenant, body=body, headers=headers)
            except PermissionError:
                self.send_error(401, "invalid signature")
                return
            except Exception as exc:
                self.log_message("tenant webhook failed: %s", exc)
                self.send_error(500, "webhook handling failed")
                return
            raw = (json.dumps(payload) + "\n").encode("utf-8")
            code = 202 if payload.get("should_dispatch") else 200
            self._send(code, raw, "application/json; charset=utf-8")
            return

        if remainder == "/api/queue/worker-once":
            operator = self._authorize_console()
            if operator is None:
                return
            processed = run_worker(
                repo_root=tenant.repo_root,
                fleet_path=tenant.fleet_path,
                once=True,
                token_env=tenant.token_env,
            )
            raw = json.dumps(
                {
                    "ok": True,
                    "tenant": tenant_id,
                    "processed": processed,
                    "operator": operator,
                }
            )
            self._send(200, (raw + "\n").encode("utf-8"), "application/json; charset=utf-8")
            return

        if remainder == "/api/queue/drain-pending":
            operator = self._authorize_console()
            if operator is None:
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw_body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._send(
                    400,
                    b'{"error":"invalid_json"}\n',
                    "application/json; charset=utf-8",
                )
                return
            if not isinstance(payload, dict):
                payload = {}
            from issue_fix_bot.queue import drain_pending_jobs

            result = drain_pending_jobs(
                repo_root=tenant.repo_root,
                fleet_path=tenant.fleet_path,
                include_failed=bool(payload.get("include_failed", True)),
                reason=str(payload.get("reason") or "drained by operator"),
            )
            result["tenant"] = tenant_id
            result["operator"] = operator
            self._send(
                200,
                (json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"),
                "application/json; charset=utf-8",
            )
            return

        self.send_error(404)


def _worker_loop(
    tenants: dict[str, TenantRuntime],
    *,
    poll_interval: float,
    stop_event: threading.Event,
) -> None:
    while not stop_event.is_set():
        for tenant in tenants.values():
            if stop_event.is_set():
                break
            settings = load_queue_settings(repo_root=tenant.repo_root, fleet_path=tenant.fleet_path)
            if not settings.enabled:
                continue
            try:
                run_worker(
                    repo_root=tenant.repo_root,
                    fleet_path=tenant.fleet_path,
                    once=True,
                    token_env=tenant.token_env,
                )
            except Exception as exc:  # noqa: BLE001 - keep loop alive
                print(f"controlplane worker tenant={tenant.id} error={exc}")
        stop_event.wait(poll_interval)


def serve_controlplane(
    *,
    config: ControlPlaneConfig,
    base_dir: Path,
    env: dict[str, str] | None = None,
) -> tuple[ThreadingHTTPServer, threading.Event, threading.Thread]:
    tenants = resolve_tenants(config, base_dir=base_dir, env=env)
    auth = resolve_operators(config, env=env)

    class BoundHandler(ControlPlaneHandler):
        pass

    BoundHandler.tenants = tenants
    BoundHandler.auth = auth
    settings, store = create_platform(repo_root=base_dir, env=env)
    BoundHandler.platform_settings = settings
    BoundHandler.platform_store = store
    BoundHandler.platform_repo_root = base_dir
    server = ThreadingHTTPServer((config.host, config.port), BoundHandler)
    from issue_fix_bot.webhook_heartbeat import WebhookHeartbeatKeeper

    keepers: list[WebhookHeartbeatKeeper] = []
    seen_roots: set[Path] = set()
    for tenant in tenants.values():
        root = Path(tenant.repo_root).resolve()
        if root in seen_roots:
            continue
        seen_roots.add(root)
        keeper = WebhookHeartbeatKeeper(
            root,
            source=f"controlplane:{tenant.id}",
            interval_seconds=30.0,
        )
        keeper.start()
        keepers.append(keeper)
    server.webhook_heartbeat_keepers = keepers  # type: ignore[attr-defined]
    stop_event = threading.Event()
    worker = threading.Thread(
        target=_worker_loop,
        kwargs={
            "tenants": tenants,
            "poll_interval": config.worker_poll_interval,
            "stop_event": stop_event,
        },
        daemon=True,
        name="controlplane-worker",
    )
    worker.start()
    return server, stop_event, worker
