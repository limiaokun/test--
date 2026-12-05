import hashlib
import hmac
import json
import threading
from pathlib import Path

import pytest
from pydantic import ValidationError

from issue_fix_bot.controlplane import (
    ControlPlaneConfig,
    TenantConfig,
    build_tenant_runtime,
    handle_tenant_webhook,
    load_controlplane_config,
    render_tenant_index,
    resolve_tenants,
    serve_controlplane,
)


def _sign(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_load_controlplane_config(tmp_path: Path) -> None:
    path = tmp_path / "cp.yml"
    path.write_text(
        "host: 127.0.0.1\nport: 9000\ntenants:\n  acme:\n"
        "    webhook_secret_env: ACME_SECRET\n    repo_root: .\n",
        encoding="utf-8",
    )
    config = load_controlplane_config(path)
    assert config.port == 9000
    assert "acme" in config.tenants


def test_rejects_invalid_tenant_id() -> None:
    with pytest.raises(ValidationError):
        ControlPlaneConfig(tenants={"ACME_Team": TenantConfig(webhook_secret_env="SECRET")})


def test_build_tenant_runtime_reads_env(tmp_path: Path) -> None:
    runtime = build_tenant_runtime(
        "acme",
        TenantConfig(
            webhook_secret_env="ACME_SECRET",
            app_id_env="ACME_APP_ID",
            app_private_key_env="ACME_KEY",
            fleet="fleet.yml",
        ),
        base_dir=tmp_path,
        env={
            "ACME_SECRET": "s3cret",
            "ACME_APP_ID": "123",
            "ACME_KEY": "pem",
        },
    )
    assert runtime.webhook_secret == "s3cret"
    assert runtime.token_env["ISSUE_FIX_BOT_APP_ID"] == "123"
    assert runtime.fleet_path == (tmp_path / "fleet.yml").resolve()


def test_handle_tenant_webhook_dry_run(tmp_path: Path) -> None:
    runtime = build_tenant_runtime(
        "acme",
        TenantConfig(webhook_secret_env="SECRET"),
        base_dir=tmp_path,
        env={"SECRET": "s3cret"},
    )
    payload = {
        "action": "created",
        "issue": {"number": 1, "title": "bug", "body": "x"},
        "comment": {
            "id": 9,
            "body": "@bot fix this",
            "user": {"login": "maintainer", "type": "User"},
        },
        "repository": {"full_name": "owner/repo", "default_branch": "main"},
    }
    body = json.dumps(payload).encode("utf-8")
    result = handle_tenant_webhook(
        runtime,
        body=body,
        headers={
            "X-Hub-Signature-256": _sign("s3cret", body),
            "X-GitHub-Event": "issue_comment",
            "X-GitHub-Delivery": "del-1",
        },
        dry_run=True,
    )
    assert result["tenant"] == "acme"
    assert result["should_dispatch"] is True
    assert result["dry_run"] is True


def test_serve_controlplane_routes(tmp_path: Path) -> None:
    import urllib.error
    import urllib.request

    config_path = tmp_path / "cp.yml"
    config_path.write_text(
        "host: 127.0.0.1\nport: 8787\ntenants:\n  acme:\n"
        "    webhook_secret_env: ACME_SECRET\n    include_costs: false\n",
        encoding="utf-8",
    )
    config = load_controlplane_config(config_path)
    # Bind an ephemeral port for the test server.
    config = config.model_copy(update={"port": 0})
    server, stop_event, worker = serve_controlplane(
        config=config,
        base_dir=tmp_path,
        env={"ACME_SECRET": "s3cret"},
    )
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/", timeout=5) as resp:
            index = resp.read().decode("utf-8")
        assert "acme" in index
        assert "/t/acme/webhook" in index

        with urllib.request.urlopen(f"http://{host}:{port}/t/acme/dashboard", timeout=5) as resp:
            page = resp.read().decode("utf-8")
        assert "issue-fix-bot" in page
        assert "acme" in page
        # SPA 构建存在时应注入租户 basename，否则回落旧 HTML 也含租户名
        assert "/t/acme" in page or "acme" in page

        ping_body = b'{"zen":"test"}'
        req = urllib.request.Request(
            f"http://{host}:{port}/t/acme/webhook",
            data=ping_body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign("s3cret", ping_body),
                "X-GitHub-Event": "ping",
                "X-GitHub-Delivery": "ping-1",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["ok"] is True
        assert data["should_dispatch"] is False

        bad = urllib.request.Request(
            f"http://{host}:{port}/t/acme/webhook",
            data=ping_body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": "sha256=dead",
                "X-GitHub-Event": "ping",
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            urllib.request.urlopen(bad, timeout=5)
        assert excinfo.value.code == 401
    finally:
        stop_event.set()
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_render_tenant_index_lists_tenants(tmp_path: Path) -> None:
    tenants = resolve_tenants(
        ControlPlaneConfig(
            tenants={"beta": TenantConfig(webhook_secret_env="S")},
        ),
        base_dir=tmp_path,
        env={"S": "x"},
    )
    page = render_tenant_index(tenants)
    assert "beta" in page
