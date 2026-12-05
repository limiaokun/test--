"""B3.0 foundation: schema, provider fail-closed, contracts (no real Docker tools)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from issue_fix_bot.platform.b3.contracts import (
    ExecutionPermitView,
    OutboxStatusUpdate,
    ToolExecutionRequest,
    UnimplementedToolExecutor,
)
from issue_fix_bot.platform.b3.provider import (
    DockerEnvironmentNotReady,
    build_execution_environment_provider,
    resolve_execution_environment_mode,
)
from issue_fix_bot.platform.b3.repository import B3Repository
from issue_fix_bot.platform.b3.schema import B3_0_MIGRATION_ID
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.migrate import HEAD_REVISION, migration_status, upgrade_database
from issue_fix_bot.platform.store import PlatformStore
from issue_fix_bot.timeutil import iso_utc, utc_now


def _store(tmp_path: Path) -> PlatformStore:
    return PlatformStore(PlatformDB(tmp_path / "platform.sqlite3"))


def _seed_execution(store: PlatformStore) -> tuple[int, str]:
    user = store.upsert_user_from_github(
        {"id": 91001, "login": "b3dev", "name": "B3", "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    tmpl, ver = store.create_agent_template(
        tenant_id=tenant.id,
        slug="b3-coder",
        name="B3 Coder",
        role="coder",
        capabilities=["code"],
        created_by=user.id,
    )
    inst = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tmpl.id,
        template_version_id=ver.id,
        name="b3-agent",
        created_by=user.id,
    )
    exe = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=inst.id,
        repository="acme/demo",
        mode="local",
        created_by=user.id,
    )
    return tenant.id, exe.id


def test_b3_0_migration_on_new_db(tmp_path: Path) -> None:
    db_path = tmp_path / "platform.sqlite3"
    result = upgrade_database(db_path, do_backup=False)
    assert result["ok"] is True
    assert B3_0_MIGRATION_ID in result["after"]["applied"]
    assert HEAD_REVISION in result["after"]["applied"]
    status = migration_status(db_path)
    assert status.up_to_date is True
    assert status.pending == []


def test_b3_0_repeat_migration_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "platform.sqlite3"
    first = upgrade_database(db_path, do_backup=False)
    second = upgrade_database(db_path, do_backup=False)
    assert first["ok"] and second["ok"]
    assert second["applied_now"] == []


def test_b3_0_upgrade_existing_db(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.sqlite3"
    PlatformDB(db_path)
    conn = sqlite3.connect(db_path)
    for t in (
        "apply_operations",
        "workspaces",
        "tool_operations",
        "execution_outbox",
        "execution_attempts",
        "dispatcher_singleton",
    ):
        conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.execute("DELETE FROM schema_migrations WHERE id = ?", (B3_0_MIGRATION_ID,))
    conn.commit()
    conn.close()

    before = migration_status(db_path)
    assert B3_0_MIGRATION_ID in before.pending

    result = upgrade_database(db_path, do_backup=False)
    assert result["ok"] is True
    assert B3_0_MIGRATION_ID in result["applied_now"]

    repo = B3Repository(PlatformDB(db_path))
    names = repo.schema_table_names()
    for required in (
        "execution_attempts",
        "tool_operations",
        "execution_outbox",
        "dispatcher_singleton",
        "workspaces",
        "apply_operations",
    ):
        assert required in names


def test_b3_0_schema_constraints(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    tenant_id, execution_id = _seed_execution(store)

    att = repo.create_execution_attempt(
        tenant_id=tenant_id, execution_id=execution_id, attempt_generation=1
    )
    assert att.tools_armed is False
    assert att.attempt_generation == 1

    with pytest.raises(sqlite3.IntegrityError):
        repo.create_execution_attempt(
            tenant_id=tenant_id, execution_id=execution_id, attempt_generation=1
        )

    repo.insert_outbox(
        idempotency_key="idem-1",
        delivery_id="del-1",
        execution_id=execution_id,
        attempt_id=att.id,
        attempt_generation=1,
    )
    with pytest.raises(sqlite3.IntegrityError):
        repo.insert_outbox(
            idempotency_key="idem-1",
            delivery_id="del-2",
            execution_id=execution_id,
        )

    d0 = repo.get_dispatcher_singleton()
    assert d0.id == "default"
    assert d0.fence_token == 0
    d1 = repo.bump_dispatcher_fence_for_test(owner="disp-a")
    assert d1.fence_token == 1
    assert d1.owner == "disp-a"

    # Required attempt columns present
    cols = {c["name"] for c in repo.table_info("execution_attempts")}
    for need in (
        "attempt_generation",
        "provision_lease_owner",
        "provision_lease_until",
        "scanner_claim_owner",
        "scanner_claim_until",
        "bound_container_id",
        "tools_armed",
    ):
        assert need in cols


def test_workspace_and_apply_operation_status_separation(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    tenant_id, execution_id = _seed_execution(store)
    ws = repo.upsert_workspace(
        workspace_key="ws/acme/demo",
        tenant_id=tenant_id,
        status="WRITABLE",
        path="/tmp/ws",
    )
    att = repo.create_execution_attempt(
        tenant_id=tenant_id,
        execution_id=execution_id,
        workspace_key=ws.workspace_key,
    )
    op = repo.create_apply_operation(
        workspace_key=ws.workspace_key,
        tenant_id=tenant_id,
        execution_id=execution_id,
        attempt_id=att.id,
        attempt_generation=att.attempt_generation,
        owner="apply-1",
        status="APPLYING",
    )
    repo.set_workspace_status(ws.workspace_key, status="APPLYING")
    repo.finish_apply_operation(op.id, status="FAILED", error="boom")
    repo.set_workspace_status(
        ws.workspace_key, status="DIRTY", dirty_reason="apply_failed"
    )

    closed = repo.get_apply_operation(op.id)
    ws2 = repo.get_workspace(ws.workspace_key)
    assert closed is not None and closed.status == "FAILED"
    assert ws2 is not None and ws2.status == "DIRTY"
    assert ws2.dirty_reason == "apply_failed"


def test_tool_op_shares_workspace_key(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    tenant_id, execution_id = _seed_execution(store)
    key = "ws/shared"
    repo.upsert_workspace(workspace_key=key, tenant_id=tenant_id)
    att = repo.create_execution_attempt(
        tenant_id=tenant_id, execution_id=execution_id, workspace_key=key
    )
    top = repo.create_tool_operation(
        tenant_id=tenant_id,
        attempt_id=att.id,
        attempt_generation=att.attempt_generation,
        op_type="write",
        workspace_key=key,
    )
    assert top.workspace_key == key


def test_provider_mode_selection_local() -> None:
    assert resolve_execution_environment_mode(explicit="local") == "local"
    p = build_execution_environment_provider(mode="local")
    assert p.mode == "local"
    p.ensure_ready()


def test_docker_provider_not_ready_fail_closed() -> None:
    p = build_execution_environment_provider(mode="docker")
    assert p.mode == "docker"
    with pytest.raises(DockerEnvironmentNotReady, match="Fail-closed"):
        p.ensure_ready()


def test_docker_mode_resolve_does_not_fallback_local(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assignment = SimpleNamespace(id="asg_test", agent_instance_id="agi_test")
    p = build_execution_environment_provider(mode="docker")
    with pytest.raises(DockerEnvironmentNotReady):
        p.resolve(store, tenant_id=1, assignment=assignment, repo_root=tmp_path)


def test_invalid_mode_rejected() -> None:
    with pytest.raises(ValueError):
        resolve_execution_environment_mode(explicit="auto")


def test_tool_executor_contract_refuses_real_tools() -> None:
    ex = UnimplementedToolExecutor()
    result = ex.execute(
        ToolExecutionRequest(
            attempt_id="att_x",
            attempt_generation=1,
            workspace_key="ws/k",
            op_type="shell",
            payload={"command": "echo hi"},
        )
    )
    assert result.ok is False
    assert result.status == "FAILED"
    assert "B3.0" in (result.error or "")
    assert result.detail.get("tools_open") is False


def test_execution_permit_view_is_contract_only() -> None:
    view = ExecutionPermitView(
        attempt_id="att_1",
        attempt_generation=2,
        status="RUNNING",
        tools_armed=False,
        worker_id="w1",
    )
    assert view.tools_armed is False


def test_outbox_conditional_update_respects_dispatcher_token(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    _tenant_id, execution_id = _seed_execution(store)
    ob = repo.insert_outbox(
        idempotency_key="k2",
        delivery_id="d2",
        execution_id=execution_id,
    )
    repo.bump_dispatcher_fence_for_test(owner="A", lease_until=iso_utc(utc_now()))
    ok, _ = repo.update_outbox_status_conditional(
        OutboxStatusUpdate(
            outbox_id=ob.id,
            expected_status="pending",
            new_status="sent",
            queue_job_id="job-1",
            dispatcher_owner="A",
            fence_token=1,
        )
    )
    assert ok is True
    ok2, _ = repo.update_outbox_status_conditional(
        OutboxStatusUpdate(
            outbox_id=ob.id,
            expected_status="sent",
            new_status="failed",
            dispatcher_owner="A",
            fence_token=0,
        )
    )
    assert ok2 is False


def test_no_real_docker_tools_exported() -> None:
    from issue_fix_bot.platform import b3 as b3pkg

    assert not hasattr(b3pkg, "DockerToolExecutor")
    p = build_execution_environment_provider(mode="docker")
    with pytest.raises(DockerEnvironmentNotReady):
        p.ensure_ready()


def test_execution_environment_module_reexports() -> None:
    from issue_fix_bot.platform.execution_environment import (
        DEFAULT_EXECUTION_ENVIRONMENT_PROVIDER,
        DockerEnvironmentNotReady,
        build_execution_environment_provider,
    )

    assert DEFAULT_EXECUTION_ENVIRONMENT_PROVIDER.mode == "local"
    with pytest.raises(DockerEnvironmentNotReady):
        build_execution_environment_provider(mode="docker").ensure_ready()
