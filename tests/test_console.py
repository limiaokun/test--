import json
from pathlib import Path

from issue_fix_bot.console import build_console_snapshot, render_console_html
from issue_fix_bot.dispatch import FleetRepoStatus, FleetStatusReport
from issue_fix_bot.queue import JobQueue, QueueSettings


def test_build_snapshot_includes_queue_jobs(tmp_path: Path) -> None:
    queue_dir = tmp_path / "queue"
    settings = QueueSettings(
        enabled=True,
        directory=queue_dir,
        max_inflight=2,
        max_attempts=3,
        retry_backoff_seconds=1.0,
    )
    JobQueue(settings).enqueue(
        repository="owner/repo",
        client_payload={
            "action": "created",
            "issue": {"number": 42, "title": "broken login"},
            "comment": {"body": "/fix please", "id": 1, "user": {"login": "alice"}},
        },
        delivery_id="d1",
        reason="dispatch fix",
    )
    github = tmp_path / ".github"
    github.mkdir()
    (github / "issue-fix-bot.fleet.yml").write_text(
        f"queue_enabled: true\nqueue_directory: {queue_dir.as_posix()}\n",
        encoding="utf-8",
    )

    def fake_collect(**kwargs):
        return FleetStatusReport(
            repositories=[
                FleetRepoStatus(
                    repository="owner/repo",
                    installation_id=1,
                    private=False,
                    enabled=True,
                    disabled_reason=None,
                    daily_cost_usd=0.5,
                    daily_cost_limit=10.0,
                )
            ],
            fleet_path=github / "issue-fix-bot.fleet.yml",
            fleet_daily_cost_limit=20.0,
            fleet_daily_cost_usd=0.5,
            enabled_count=1,
            disabled_count=0,
        )

    snapshot = build_console_snapshot(
        repo_root=tmp_path,
        include_costs=False,
        collect_fleet=fake_collect,
    )
    assert snapshot.fleet is not None
    assert snapshot.fleet["enabled_count"] == 1
    assert snapshot.queue["pending"] == 1
    assert snapshot.jobs[0]["repository"] == "owner/repo"
    assert snapshot.jobs[0]["issue_number"] == 42
    assert snapshot.jobs[0]["issue_title"] == "broken login"
    assert snapshot.jobs[0]["mode"] == "fix"

    page = render_console_html(snapshot)
    assert "issue-fix-bot" in page
    assert "owner/repo" in page
    assert "修复任务" in page
    assert "仓库覆盖" in page
    assert "排队中" in page
    assert "#42" in page
    assert "推进一次" in page
    assert "alert(" not in page
    assert "年" in page
    assert "/api/status" in page


def test_console_serves_spa_when_dist_present(tmp_path: Path) -> None:
    import threading
    import urllib.request

    from issue_fix_bot.console import serve_console

    dist = tmp_path / "frontend" / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html lang='zh-CN'><body>运维控制台SPA</body></html>",
        encoding="utf-8",
    )
    (assets / "app.js").write_text("console.log('ok')", encoding="utf-8")

    server = serve_console(
        host="127.0.0.1",
        port=0,
        repo_root=tmp_path,
        include_costs=False,
    )
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/dashboard", timeout=5) as resp:
            body = resp.read().decode("utf-8")
        assert "运维控制台SPA" in body
        with urllib.request.urlopen(f"http://{host}:{port}/assets/app.js", timeout=5) as resp:
            assert b"console.log" in resp.read()
    finally:
        server.shutdown()
        server.server_close()


def test_build_snapshot_records_fleet_error(tmp_path: Path) -> None:
    def boom(**kwargs):
        raise RuntimeError("no app credentials")

    snapshot = build_console_snapshot(
        repo_root=tmp_path,
        collect_fleet=boom,
    )
    assert snapshot.fleet is None
    assert snapshot.fleet_error is not None
    assert "no app credentials" in snapshot.fleet_error
    assert "RuntimeError" in render_console_html(snapshot)


def test_console_api_status_roundtrip(tmp_path: Path) -> None:
    import threading
    import urllib.error
    import urllib.request

    from issue_fix_bot.auth import AuthDirectory
    from issue_fix_bot.console import serve_console

    server = serve_console(
        host="127.0.0.1",
        port=0,
        repo_root=tmp_path,
        include_costs=False,
        auth=AuthDirectory.from_token("s3cret", operator="alice"),
    )
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=5) as resp:
            assert json.loads(resp.read().decode("utf-8"))["ok"] is True

        try:
            urllib.request.urlopen(f"http://{host}:{port}/api/status", timeout=30)
            raised = False
        except urllib.error.HTTPError as exc:
            raised = True
            assert exc.code == 401
        assert raised

        req = urllib.request.Request(
            f"http://{host}:{port}/api/status",
            headers={"Authorization": "Bearer s3cret"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["operator"] == "alice"
        assert data["queue"]["pending"] == 0
    finally:
        server.shutdown()
        server.server_close()
