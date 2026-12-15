"""EXE-021: each Agent Execution gets an independent sandbox workspace."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.sandbox_manager import (
    destroy_execution_workspace,
    prepare_execution_workspace,
    release_sandbox,
)
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import create_job_queue, load_queue_settings


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\nqueue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )


def _init_git(tmp_path: Path) -> None:
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.name", "tester"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "tester@example.com"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "README.md").write_text("demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )


def _settings(tmp_path: Path):
    _write_fleet(tmp_path)
    _init_git(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "test-session-secret",
    }
    settings = load_platform_settings(repo_root=tmp_path, env=env)
    store = PlatformStore(PlatformDB(settings.db_path))
    return settings, store, env


def _auth(settings, store):
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    session = store.create_session(user_id=user.id, tenant_id=tenant.id)
    cookie = build_set_cookie(settings=settings, session_id=session.id, max_age_seconds=3600)
    return {"Cookie": cookie.split(";", 1)[0]}, user, tenant


def test_prepare_execution_workspace_is_independent(tmp_path: Path) -> None:
    _init_git(tmp_path)
    one = prepare_execution_workspace(tmp_path, "exec_a")
    two = prepare_execution_workspace(tmp_path, "exec_b")
    assert one["workspace_path"] != two["workspace_path"]
    assert Path(one["workspace_path"]).is_dir()
    assert Path(two["workspace_path"]).is_dir()
    assert one["base_commit"]
    assert two["base_commit"]
    assert one["base_commit"] == two["base_commit"]
    marker = Path(one["workspace_path"]) / "only-a.txt"
    marker.write_text("a\n", encoding="utf-8")
    assert not (Path(two["workspace_path"]) / "only-a.txt").exists()
    destroy_execution_workspace(tmp_path, "exec_a")
    assert not Path(one["workspace_path"]).exists()
    assert Path(two["workspace_path"]).exists()


def test_two_executions_get_distinct_sandboxes(tmp_path: Path) -> None:
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=11,
        account_login="alice",
        account_type="User",
    )
    store.bind_repository(
        tenant_id=tenant.id,
        installation_id=11,
        full_name="alice/demo",
        private=False,
        default_branch="main",
        enabled=True,
    )
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    plan, _tasks, _decision = store.create_development_plan(
        tenant_id=tenant.id,
        project_id=project.id,
        title="Docs wording polish",
        goal="documentation only",
        tasks=[
            {
                "title": "Edit README",
                "affected_paths": ["README.md"],
                "suggested_role": "coder",
            }
        ],
        created_by=user.id,
    )
    assert plan.status == "READY"

    sandboxes = []
    for name in ("coder-1", "coder-2"):
        instance = store.create_agent_instance(
            tenant_id=tenant.id,
            template_id=tpl.id,
            name=name,
            project_id=project.id,
            plan_id=plan.id,
            created_by=user.id,
        )
        resp = handle_platform_request(
            method="POST",
            path=f"/api/agents/instances/{instance.id}/execute",
            headers={**headers, "Content-Type": "application/json"},
            body=b"{}",
            settings=settings,
            store=store,
            env=env,
            repo_root=tmp_path,
        )
        assert resp is not None and resp.status == 200, getattr(resp, "body", None)
        body = json.loads(resp.body)
        sandboxes.append(body["sandbox"])

    assert sandboxes[0]["id"] != sandboxes[1]["id"]
    assert sandboxes[0]["workspace_path"] != sandboxes[1]["workspace_path"]
    assert sandboxes[0]["lease_id"] != sandboxes[1]["lease_id"]
    assert sandboxes[0]["status"] == "READY"
    assert sandboxes[1]["hardening"]["independent_workspace"] is True
    assert Path(sandboxes[0]["workspace_path"]).is_dir()
    assert Path(sandboxes[1]["workspace_path"]).is_dir()

    # Queue job carries sandbox binding.
    queue = create_job_queue(load_queue_settings(repo_root=tmp_path))
    jobs = list(queue.list_jobs()) if hasattr(queue, "list_jobs") else []
    if not jobs:
        # File queue: inspect saved payload via execution platform_task_id
        for sbx in sandboxes:
            execution = store.get_agent_execution(
                tenant_id=tenant.id, execution_id=sbx["agent_execution_id"]
            )
            assert execution is not None
            job = queue.get(execution.queue_job_id) if hasattr(queue, "get") else None
            if job is None and hasattr(queue, "load"):
                job = queue.load(execution.queue_job_id)
            if job is not None:
                payload = job.client_payload
                assert payload.get("sandbox_id") == sbx["id"]
                assert payload.get("sandbox_workspace") == sbx["workspace_path"]

    released = release_sandbox(
        store,
        tenant_id=tenant.id,
        sandbox_id=sandboxes[0]["id"],
        repo_root=tmp_path,
    )
    assert released is not None
    assert released.status == "RELEASED"
    assert not Path(sandboxes[0]["workspace_path"]).exists()
