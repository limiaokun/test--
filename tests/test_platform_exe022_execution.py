"""EXE-022/024: worker runs inside independent sandbox and collects artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.queue import create_job_queue, load_queue_settings, process_one_job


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
        "ISSUE_FIX_BOT_SANDBOX_COLLECT_ONLY": "1",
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


def test_worker_runs_in_sandbox_and_indexes_artifacts(tmp_path: Path) -> None:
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

    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="coder-local",
        project_id=project.id,
        plan_id=plan.id,
        created_by=user.id,
    )

    resp = handle_platform_request(
        method="POST",
        path=f"/api/agents/instances/{instance.id}/execute",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"collect_only": True}).encode(),
        settings=settings,
        store=store,
        env=env,
        repo_root=tmp_path,
    )
    assert resp is not None and resp.status == 200, getattr(resp, "body", None)
    body = json.loads(resp.body)
    sandbox = body["sandbox"]
    execution_id = body["execution"]["id"]
    job_id = body["execution"]["queue_job_id"]
    workspace = Path(sandbox["workspace_path"])
    assert workspace.is_dir()

    # Stamp collect_only onto the queued payload for deterministic local run.
    queue = create_job_queue(load_queue_settings(repo_root=tmp_path))
    job = queue.load(job_id)
    assert job is not None
    job.client_payload = {**dict(job.client_payload), "collect_only": True}
    queue.save(job)

    processed = process_one_job(queue, repo_root=tmp_path, token_env=env)
    assert processed is not None
    assert processed.status == "succeeded", processed.last_error

    execution = store.get_agent_execution(tenant_id=tenant.id, execution_id=execution_id)
    assert execution is not None
    assert execution.status == "SUCCEEDED"

    sbx = store.get_sandbox_instance(tenant_id=tenant.id, sandbox_id=sandbox["id"])
    assert sbx is not None
    assert sbx.status == "READY"
    assert sbx.hardening.get("artifact_dir")
    assert (workspace / "SANDBOX_RUN.md").is_file()

    artifacts = store.list_task_artifacts(job_id)
    kinds = {a.kind for a in artifacts}
    assert "agent_result" in kinds
    assert "patch" in kinds
    assert "sandbox_report" in kinds

    artifact_dir = Path(str(sbx.hardening["artifact_dir"]))
    assert (artifact_dir / "changes.patch").is_file()
    patch_text = (artifact_dir / "changes.patch").read_text(encoding="utf-8")
    assert "SANDBOX_RUN.md" in patch_text
