"""前后端联调：SPA 页面 + /api/status + worker-once。"""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

from issue_fix_bot.console import resolve_frontend_dist, serve_console


def test_spa_api_worker_roundtrip(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    dist = resolve_frontend_dist(repo_root)
    if dist is None:
        # 未构建时跳过联调（CI 可先 npm run build）
        return

    # 用仓库真实 dist，但队列落到 tmp，避免污染
    github = tmp_path / ".github"
    github.mkdir()
    queue_dir = tmp_path / "queue"
    (github / "issue-fix-bot.fleet.yml").write_text(
        f"queue_enabled: true\nqueue_directory: {queue_dir.as_posix()}\n",
        encoding="utf-8",
    )

    # 把 frontend/dist 挂到 tmp，让 resolve 能找到
    link_frontend = tmp_path / "frontend"
    link_frontend.mkdir()
    # 直接复制 index 引用不够（assets 哈希）；改用真实 repo_root serve
    server = serve_console(
        host="127.0.0.1",
        port=0,
        repo_root=repo_root,
        fleet_path=github / "issue-fix-bot.fleet.yml",
        include_costs=False,
    )
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=5) as resp:
            assert json.loads(resp.read().decode())["ok"] is True

        with urllib.request.urlopen(f"http://{host}:{port}/dashboard", timeout=5) as resp:
            html = resp.read().decode("utf-8")
        assert 'id="root"' in html
        assert "__IFB_BASENAME__" in html

        with urllib.request.urlopen(f"http://{host}:{port}/api/status", timeout=30) as resp:
            status = json.loads(resp.read().decode())
        assert "queue" in status
        assert "jobs" in status

        req = urllib.request.Request(
            f"http://{host}:{port}/api/queue/worker-once",
            method="POST",
            data=b"",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode())
        assert result["ok"] is True
        assert "processed" in result
    finally:
        server.shutdown()
        server.server_close()
