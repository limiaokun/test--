"""Console bootstrap, execution filters and repository task stats."""

from __future__ import annotations

from pathlib import Path

from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.http_api import handle_platform_request
from issue_fix_bot.platform.session import build_set_cookie
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.backends.base import RuntimeDescriptor


def _write_fleet(tmp_path: Path) -> None:
    github = tmp_path / ".github"
    github.mkdir(exist_ok=True)
    (github / "issue-fix-bot.fleet.yml").write_text(
        "require_allowlist: false\nqueue_enabled: true\nqueue_directory: .issue-fix-bot/queue\n",
        encoding="utf-8",
    )


def _settings(tmp_path: Path):
    _write_fleet(tmp_path)
    env = {
        "ISSUE_FIX_BOT_PLATFORM_ENABLED": "1",
        "ISSUE_FIX_BOT_PLATFORM_DB": str(default_db_path(tmp_path)),
        "ISSUE_FIX_BOT_PUBLIC_BASE_URL": "http://127.0.0.1:8788",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_ID": "client",
        "ISSUE_FIX_BOT_OAUTH_CLIENT_SECRET": "secret",
        "ISSUE_FIX_BOT_SESSION_SECRET": "console-bootstrap-secret",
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


def _seed(tmp_path: Path):
    settings, store, env = _settings(tmp_path)
    headers, user, tenant = _auth(settings, store)
    project = store.ensure_default_project(tenant.id)
    store.upsert_installation(
        tenant_id=tenant.id,
        installation_id=11,
        account_login="alice",
        account_type="User",
    )
    for full_name in ("alice/demo", "alice/other"):
        store.bind_repository(
            tenant_id=tenant.id,
            installation_id=11,
            full_name=full_name,
            private=False,
            default_branch="main",
            enabled=True,
        )

    for task_id, repo, status in (
        ("task-a", "alice/demo", "running"),
        ("task-b", "alice/demo", "succeeded"),
        ("task-c", "alice/other", "pending"),
    ):
        store.upsert_task(
            id=task_id,
            tenant_id=tenant.id,
            repository=repo,
            issue_number=1,
            issue_title=task_id,
            mode="fix",
            status=status,
            queue_job_id=f"job-{task_id}",
            delivery_id=None,
            attempts=1,
            max_attempts=3,
            last_error=None,
            reason="fixture",
        )

    store.ensure_builtin_agent_templates(tenant.id)
    coder = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    reviewer = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="reviewer")
    assert coder is not None and reviewer is not None
    coder_instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=coder.id,
        name="coder-1",
        project_id=project.id,
        created_by=user.id,
    )
    reviewer_instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=reviewer.id,
        name="reviewer-1",
        project_id=project.id,
        created_by=user.id,
    )
    for _ in range(2):
        store.create_agent_execution(
            tenant_id=tenant.id,
            agent_instance_id=coder_instance.id,
            platform_task_id="task-a",
            repository="alice/demo",
            mode="fix",
            status="succeeded",
            created_by=user.id,
        )
    review_execution = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=reviewer_instance.id,
        platform_task_id="task-b",
        repository="alice/demo",
        mode="review",
        status="succeeded",
        created_by=user.id,
    )
    return (
        settings,
        store,
        env,
        headers,
        tenant,
        coder,
        reviewer,
        coder_instance,
        reviewer_instance,
        review_execution,
    )


def _get(settings, store, env, headers, path: str, repo_root: Path):
    resp = handle_platform_request(
        method="GET",
        path=path,
        headers=headers,
        body=b"",
        settings=settings,
        store=store,
        env=env,
        repo_root=repo_root,
    )
    assert resp is not None
    return resp


def test_console_bootstrap_returns_workspace_payload(tmp_path: Path) -> None:
    import json

    settings, store, env, headers, tenant, *_ = _seed(tmp_path)
    resp = _get(
        settings,
        store,
        env,
        headers,
        "/api/console/bootstrap?task_limit=1",
        tmp_path,
    )
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["overview"]["tasks"]["total"] == 3
    assert len(body["tasks"]) == 1
    assert body["model_settings"]["provider"] == "deepseek"

    repos = {row["full_name"]: row for row in body["repositories"]}
    assert repos["alice/demo"]["task_count"] == 2
    assert repos["alice/demo"]["active_task_count"] == 1
    assert repos["alice/demo"]["last_task_at"]
    assert repos["alice/other"]["task_count"] == 1
    assert repos["alice/other"]["active_task_count"] == 1


def test_agent_execution_filter_and_limit(tmp_path: Path) -> None:
    import json

    (
        settings,
        store,
        env,
        headers,
        tenant,
        coder,
        reviewer,
        coder_instance,
        reviewer_instance,
        review_execution,
    ) = _seed(tmp_path)

    resp = _get(
        settings,
        store,
        env,
        headers,
        f"/api/agents/executions?template_id={coder.id}&limit=1",
        tmp_path,
    )
    assert resp.status == 200
    executions = json.loads(resp.body)["executions"]
    assert len(executions) == 1
    assert executions[0]["agent_instance_id"] == coder_instance.id

    resp = _get(
        settings,
        store,
        env,
        headers,
        f"/api/agents/executions?template_id={reviewer.id}",
        tmp_path,
    )
    executions = json.loads(resp.body)["executions"]
    assert [row["id"] for row in executions] == [review_execution.id]
    assert executions[0]["agent_instance_id"] == reviewer_instance.id

    resp = _get(
        settings,
        store,
        env,
        headers,
        "/api/agents/executions?limit=2",
        tmp_path,
    )
    assert len(json.loads(resp.body)["executions"]) == 2


def test_repositories_include_task_stats(tmp_path: Path) -> None:
    import json

    settings, store, env, headers, tenant, *_ = _seed(tmp_path)
    resp = _get(settings, store, env, headers, "/api/repositories", tmp_path)
    assert resp.status == 200
    repos = {row["full_name"]: row for row in json.loads(resp.body)["repositories"]}
    assert repos["alice/demo"]["task_count"] == 2
    assert repos["alice/demo"]["active_task_count"] == 1
    assert repos["alice/demo"]["last_task_at"]
    assert repos["alice/other"]["task_count"] == 1
    assert repos["alice/other"]["active_task_count"] == 1


def test_runtime_endpoint_lists_backends(tmp_path: Path, monkeypatch) -> None:
    import json

    settings, store, env = _settings(tmp_path)
    headers, _user, _tenant = _auth(settings, store)
    fake = [
        RuntimeDescriptor(
            id="api",
            label="API 模型",
            kind="api",
            command=None,
            detected=True,
            runnable=True,
            notes="api",
        ),
        RuntimeDescriptor(
            id="claude-code",
            label="Claude Code",
            kind="cli",
            command="/usr/bin/claude",
            detected=True,
            runnable=True,
            version="2.1.0",
            notes="local",
        ),
    ]
    monkeypatch.setattr(
        "issue_fix_bot.backends.detect_runtimes",
        lambda **kwargs: fake,
    )
    resp = _get(settings, store, env, headers, "/api/runtimes", tmp_path)
    assert resp.status == 200
    runtimes = json.loads(resp.body)["runtimes"]
    assert [row["id"] for row in runtimes] == ["api", "claude-code"]
    assert runtimes[1]["version"] == "2.1.0"


def test_provider_config_persists_agent_backend(tmp_path: Path) -> None:
    from issue_fix_bot.platform.provider_config import upsert_from_payload

    settings, store, env = _settings(tmp_path)
    headers, _user, tenant = _auth(settings, store)
    row = upsert_from_payload(
        store,
        tenant_id=tenant.id,
        payload={"agent_backend": "claude-code"},
        config_secret=settings.config_secret,
    )
    assert row.agent_backend == "claude-code"
    row = upsert_from_payload(
        store,
        tenant_id=tenant.id,
        payload={"agent_backend": "api"},
        config_secret=settings.config_secret,
    )
    assert row.agent_backend == "api"
