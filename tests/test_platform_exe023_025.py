"""EXE-023 permission injection + EXE-025 cancel/timeout/reclaim."""

from __future__ import annotations

import json
from pathlib import Path

from issue_fix_bot.config import BotConfig
from issue_fix_bot.platform.config import load_platform_settings
from issue_fix_bot.platform.db import PlatformDB, default_db_path
from issue_fix_bot.platform.execution_control import (
    cancel_execution,
    reclaim_timed_out,
)
from issue_fix_bot.platform.sandbox_manager import (
    allocate_sandbox_for_execution,
    release_sandbox,
)
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.sandbox import (
    SafeLocalEnvironment,
    create_environment,
    sandbox_hardening_report,
)
from issue_fix_bot.sandbox_policy import (
    build_permission_profile,
    command_permission_blocked_reason,
    path_is_allowed,
    write_permission_profile,
)
from issue_fix_bot.timeutil import iso_utc, utc_now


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
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "src" / "app.py").write_text("x=1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )


def _store(tmp_path: Path) -> tuple[PlatformStore, object]:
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
    return store, settings


def test_permission_profile_and_path_policy() -> None:
    cfg = BotConfig(allowed_paths=["src/**"], sandbox_network="none")
    profile = build_permission_profile(cfg)
    assert profile["network"] == "none"
    assert profile["allowed_paths"] == ["src/**"]
    assert path_is_allowed(cfg, "src/app.py")
    assert not path_is_allowed(cfg, "README.md")
    assert not path_is_allowed(cfg, ".env")


def test_network_none_blocks_curl() -> None:
    cfg = BotConfig(sandbox_network="none")
    reason = command_permission_blocked_reason("curl https://example.com", config=cfg)
    assert reason is not None
    assert "network" in reason
    assert command_permission_blocked_reason("python -m pytest", config=cfg) is None


def test_create_environment_writes_policy(tmp_path: Path) -> None:
    cfg = BotConfig(sandbox="local", allowed_paths=["src/**"])
    env, mode = create_environment(cfg, tmp_path)
    assert mode == "local"
    policy = tmp_path / ".issue-fix-bot" / "sandbox-policy.json"
    assert policy.is_file()
    data = json.loads(policy.read_text(encoding="utf-8"))
    assert data["allowed_paths"] == ["src/**"]
    assert isinstance(env, SafeLocalEnvironment)
    blocked = env.execute({"command": "wget http://x"})
    assert blocked["returncode"] == 126
    env.cleanup()


def test_hardening_report_includes_permissions() -> None:
    report = sandbox_hardening_report(BotConfig(allowed_paths=["lib/**"]), mode="local")
    assert report["permissions"]["allowed_paths"] == ["lib/**"]
    assert report["command_policy"] == "blocklist"


def test_allocate_injects_permissions(tmp_path: Path) -> None:
    store, _settings = _store(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 1, "login": "alice", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="coder-x",
        project_id=project.id,
        created_by=user.id,
    )
    execution = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=instance.id,
        status="QUEUED",
        repository="alice/demo",
        mode="fix",
        created_by=user.id,
    )
    sandbox = allocate_sandbox_for_execution(
        store,
        tenant_id=tenant.id,
        execution=execution,
        repo_root=tmp_path,
        created_by=user.id,
        lease_seconds=60,
    )
    hardening = sandbox.hardening
    assert isinstance(hardening, dict)
    assert "permissions" in hardening
    assert hardening["permissions"]["command_policy"] == "blocklist"
    policy_path = Path(hardening["permission_policy_path"])
    assert policy_path.is_file()
    release_sandbox(
        store, tenant_id=tenant.id, sandbox_id=sandbox.id, repo_root=tmp_path
    )


def test_cancel_execution_releases_sandbox(tmp_path: Path) -> None:
    store, _settings = _store(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 2, "login": "bob", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="coder-cancel",
        project_id=project.id,
        created_by=user.id,
    )
    execution = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=instance.id,
        status="RUNNING",
        repository="bob/demo",
        mode="fix",
        created_by=user.id,
    )
    sandbox = allocate_sandbox_for_execution(
        store,
        tenant_id=tenant.id,
        execution=execution,
        repo_root=tmp_path,
        created_by=user.id,
        lease_seconds=120,
    )
    workspace = Path(sandbox.workspace_path or "")
    assert workspace.is_dir()

    result = cancel_execution(
        store,
        tenant_id=tenant.id,
        execution_id=execution.id,
        repo_root=tmp_path,
        reason="test cancel",
        also_cancel_task=False,
    )
    assert result["ok"] is True
    assert sandbox.id in result["released_sandboxes"]
    updated = store.get_agent_execution(
        tenant_id=tenant.id, execution_id=execution.id
    )
    assert updated is not None
    assert updated.status == "CANCELLED"
    assert not workspace.exists()


def test_reclaim_timed_out_marks_execution(tmp_path: Path) -> None:
    store, _settings = _store(tmp_path)
    user = store.upsert_user_from_github(
        {"id": 3, "login": "carol", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    project = store.ensure_default_project(tenant.id)
    store.ensure_builtin_agent_templates(tenant.id)
    tpl = store.get_agent_template_by_slug(tenant_id=tenant.id, slug="coder")
    assert tpl is not None
    instance = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tpl.id,
        name="coder-timeout",
        project_id=project.id,
        created_by=user.id,
    )
    execution = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=instance.id,
        status="RUNNING",
        repository="carol/demo",
        mode="fix",
        created_by=user.id,
    )
    sandbox = allocate_sandbox_for_execution(
        store,
        tenant_id=tenant.id,
        execution=execution,
        repo_root=tmp_path,
        created_by=user.id,
        lease_seconds=30,
    )
    # Force-expire the lease file.
    lease_path = (
        tmp_path / ".issue-fix-bot" / "sandbox-leases" / f"{sandbox.lease_id}.json"
    )
    assert lease_path.is_file()
    data = json.loads(lease_path.read_text(encoding="utf-8"))
    past = utc_now()
    from datetime import timedelta

    data["lease_expires_at"] = iso_utc(past - timedelta(seconds=10))
    lease_path.write_text(json.dumps(data), encoding="utf-8")

    result = reclaim_timed_out(
        store, tenant_id=tenant.id, repo_root=tmp_path
    )
    assert sandbox.id in result["reclaimed_sandboxes"]
    assert execution.id in result["timed_out_executions"]
    updated = store.get_agent_execution(
        tenant_id=tenant.id, execution_id=execution.id
    )
    assert updated is not None
    assert updated.status == "TIMED_OUT"


def test_write_permission_profile_roundtrip(tmp_path: Path) -> None:
    profile = build_permission_profile(BotConfig(allowed_paths=["a/**"]))
    path = write_permission_profile(tmp_path, profile)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["allowed_paths"] == ["a/**"]
