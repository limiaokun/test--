"""Agent B independent QA for B3.0 foundation (schema/providers/contracts).

Does not modify product code. No real Docker lifecycle claimed.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from issue_fix_bot.platform.b3.contracts import (
    ToolExecutionRequest,
    UnimplementedToolExecutor,
)
from issue_fix_bot.platform.b3.provider import (
    DockerEnvironmentNotReady,
    build_execution_environment_provider,
    resolve_execution_environment_mode,
)
from issue_fix_bot.platform.b3.repository import B3Repository
from issue_fix_bot.platform.b3.schema import B3_0_MIGRATION_ID, B3_0_SCHEMA_SQL
from issue_fix_bot.platform.db import PlatformDB
from issue_fix_bot.platform.migrate import migration_status, upgrade_database
from issue_fix_bot.platform.store import PlatformStore


def _store(tmp: Path) -> PlatformStore:
    return PlatformStore(PlatformDB(tmp / "b3qa.sqlite3"))


def _seed(store: PlatformStore) -> tuple[int, str]:
    user = store.upsert_user_from_github(
        {"id": 93001, "login": "b3qa", "name": None, "avatar_url": None}
    )
    tenant = store.primary_tenant_for_user(user.id)
    assert tenant is not None
    tmpl, ver = store.create_agent_template(
        tenant_id=tenant.id,
        slug="b3qa-coder",
        name="QA",
        role="coder",
        capabilities=["code"],
        created_by=user.id,
    )
    inst = store.create_agent_instance(
        tenant_id=tenant.id,
        template_id=tmpl.id,
        template_version_id=ver.id,
        name="b3qa-agent",
        created_by=user.id,
    )
    exe = store.create_agent_execution(
        tenant_id=tenant.id,
        agent_instance_id=inst.id,
        repository="b3qa/demo",
        mode="local",
        created_by=user.id,
    )
    return tenant.id, exe.id


# ---------- QA-01 Migration ----------


def test_qa01_fresh_db_has_b3_tables(tmp_path: Path) -> None:
    db = tmp_path / "fresh.sqlite3"
    result = upgrade_database(db, do_backup=False)
    assert result["ok"] is True
    assert B3_0_MIGRATION_ID in result["after"]["applied"]
    conn = sqlite3.connect(db)
    tables = {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    for t in (
        "execution_attempts",
        "tool_operations",
        "execution_outbox",
        "dispatcher_singleton",
        "workspaces",
        "apply_operations",
        "agent_executions",
        "tenants",
    ):
        assert t in tables
    # UNIQUE on outbox idempotency_key
    idx = conn.execute("PRAGMA index_list(execution_outbox)").fetchall()
    # Also verify via failed insert later; check sql contains UNIQUE
    assert "idempotency_key TEXT NOT NULL UNIQUE" in B3_0_SCHEMA_SQL
    # dispatcher seeded
    row = conn.execute(
        "SELECT id, fence_token FROM dispatcher_singleton WHERE id='default'"
    ).fetchone()
    assert row is not None and int(row[1]) == 0
    conn.close()


def test_qa01_upgrade_preserves_execution(tmp_path: Path) -> None:
    store = _store(tmp_path)
    tenant_id, execution_id = _seed(store)
    # Drop B3 tables + migration stamp to force upgrade path
    with store.db.connect() as conn:
        for t in (
            "apply_operations",
            "workspaces",
            "tool_operations",
            "execution_outbox",
            "execution_attempts",
            "dispatcher_singleton",
        ):
            conn.execute(f"DROP TABLE IF EXISTS {t}")
        conn.execute(
            "DELETE FROM schema_migrations WHERE id=?", (B3_0_MIGRATION_ID,)
        )
        conn.commit()
    assert B3_0_MIGRATION_ID in migration_status(store.db.path).pending
    result = upgrade_database(store.db.path, do_backup=False)
    assert result["ok"] is True
    # Existing execution still present
    exe = store.get_agent_execution(tenant_id=tenant_id, execution_id=execution_id)
    assert exe is not None and exe.id == execution_id


def test_qa01_repeat_migration_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "idem.sqlite3"
    assert upgrade_database(db, do_backup=False)["ok"]
    second = upgrade_database(db, do_backup=False)
    assert second["ok"] and second["applied_now"] == []


def test_qa01_outbox_unique_is_database_level(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    tenant_id, execution_id = _seed(store)
    repo.insert_outbox(
        idempotency_key="uniq-a", delivery_id="d1", execution_id=execution_id
    )
    with pytest.raises(sqlite3.IntegrityError):
        with store.db.connect() as conn:
            conn.execute(
                "INSERT INTO execution_outbox "
                "(id, idempotency_key, delivery_id, execution_id, status, "
                "created_at, updated_at) VALUES ('obx_x','uniq-a','d2',?, 'pending', "
                "'t','t')",
                (execution_id,),
            )
            conn.commit()


def test_qa01_workspace_key_primary_unique(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    tenant_id, _ = _seed(store)
    repo.upsert_workspace(workspace_key="ws/stable", tenant_id=tenant_id)
    with pytest.raises(sqlite3.IntegrityError):
        with store.db.connect() as conn:
            conn.execute(
                "INSERT INTO workspaces "
                "(workspace_key, tenant_id, status, created_at, updated_at) "
                "VALUES ('ws/stable', ?, 'WRITABLE', 't', 't')",
                (tenant_id,),
            )
            conn.commit()


# ---------- QA-02 Attempt / Tool ops ----------


def test_qa02_attempt_fields_and_tool_fk(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    tenant_id, execution_id = _seed(store)
    att = repo.create_execution_attempt(
        tenant_id=tenant_id,
        execution_id=execution_id,
        attempt_generation=3,
        workspace_key="ws/k",
    )
    assert att.attempt_generation == 3
    assert att.tools_armed is False
    assert att.provision_lease_owner is None
    assert att.bound_container_id is None
    top = repo.create_tool_operation(
        tenant_id=tenant_id,
        attempt_id=att.id,
        attempt_generation=att.attempt_generation,
        op_type="write",
        workspace_key="ws/k",
    )
    assert top.attempt_id == att.id
    assert top.attempt_generation == 3
    assert top.workspace_key == "ws/k"
    # missing attempt FK
    with pytest.raises(sqlite3.IntegrityError):
        with store.db.connect() as conn:
            conn.execute(
                "INSERT INTO tool_operations "
                "(id, tenant_id, attempt_id, attempt_generation, op_type, status, "
                "created_at) VALUES ('top_bad', ?, 'att_missing', 1, 'shell', "
                "'PENDING', 't')",
                (tenant_id,),
            )
            conn.commit()
    # duplicate generation
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_execution_attempt(
            tenant_id=tenant_id, execution_id=execution_id, attempt_generation=3
        )


# ---------- QA-03 Outbox / Dispatcher ----------


def test_qa03_dispatcher_fence_and_conditional_outbox(tmp_path: Path) -> None:
    from issue_fix_bot.platform.b3.contracts import OutboxStatusUpdate

    store = _store(tmp_path)
    repo = B3Repository(store.db)
    _, execution_id = _seed(store)
    d0 = repo.get_dispatcher_singleton()
    assert d0.fence_token == 0 and d0.id == "default"
    d1 = repo.bump_dispatcher_fence_for_test(owner="owner-a")
    assert d1.fence_token == 1
    ob = repo.insert_outbox(
        idempotency_key="ob-cond", delivery_id="del", execution_id=execution_id
    )
    ok, _ = repo.update_outbox_status_conditional(
        OutboxStatusUpdate(
            outbox_id=ob.id,
            expected_status="pending",
            new_status="sent",
            dispatcher_owner="owner-a",
            fence_token=1,
        )
    )
    assert ok is True
    # stale fence cannot overwrite
    ok2, _ = repo.update_outbox_status_conditional(
        OutboxStatusUpdate(
            outbox_id=ob.id,
            expected_status="sent",
            new_status="failed",
            dispatcher_owner="owner-a",
            fence_token=0,
        )
    )
    assert ok2 is False
    cur = repo.get_outbox_by_idempotency("ob-cond")
    assert cur is not None and cur.status == "sent"


# ---------- QA-04 Workspace / Apply ----------


def test_qa04_apply_fail_does_not_auto_writable(tmp_path: Path) -> None:
    store = _store(tmp_path)
    repo = B3Repository(store.db)
    tenant_id, execution_id = _seed(store)
    key = "ws/apply-sep"
    repo.upsert_workspace(workspace_key=key, tenant_id=tenant_id, status="WRITABLE")
    att = repo.create_execution_attempt(
        tenant_id=tenant_id, execution_id=execution_id, workspace_key=key
    )
    op = repo.create_apply_operation(
        workspace_key=key,
        tenant_id=tenant_id,
        execution_id=execution_id,
        attempt_id=att.id,
        attempt_generation=att.attempt_generation,
        status="APPLYING",
    )
    repo.set_workspace_status(key, status="APPLYING")
    before_ws = repo.get_workspace(key)
    assert before_ws is not None and before_ws.status == "APPLYING"
    finished = repo.finish_apply_operation(op.id, status="FAILED", error="x")
    assert finished.status == "FAILED"
    # Critical: workspace must NOT auto-flip to WRITABLE
    after_ws = repo.get_workspace(key)
    assert after_ws is not None
    assert after_ws.status == "APPLYING"
    assert after_ws.status != "WRITABLE"


# ---------- QA-05 Provider ----------


def test_qa05_docker_fail_closed_no_local_fallback(tmp_path: Path) -> None:
    assert resolve_execution_environment_mode(explicit="local") == "local"
    local = build_execution_environment_provider(mode="local")
    local.ensure_ready()
    assert local.mode == "local"

    docker = build_execution_environment_provider(mode="docker")
    assert docker.mode == "docker"
    with pytest.raises(DockerEnvironmentNotReady, match="Fail-closed|placeholder"):
        docker.ensure_ready()
    with pytest.raises(DockerEnvironmentNotReady):
        from types import SimpleNamespace

        docker.resolve(
            _store(tmp_path),
            tenant_id=1,
            assignment=SimpleNamespace(id="a", agent_instance_id="i"),
            repo_root=tmp_path,
        )
    with pytest.raises(ValueError):
        resolve_execution_environment_mode(explicit="auto")
    # env default local
    assert (
        resolve_execution_environment_mode(env={"ISSUE_FIX_BOT_EXECUTION_ENVIRONMENT": ""})
        == "local"
    )


# ---------- QA-06 ToolExecutor contract ----------


def test_qa06_tool_executor_refuses_and_requires_ids() -> None:
    req = ToolExecutionRequest(
        attempt_id="att_1",
        attempt_generation=2,
        workspace_key="ws/k",
        op_type="shell",
        payload={"command": "id"},
    )
    assert req.attempt_id and req.attempt_generation == 2 and req.workspace_key
    result = UnimplementedToolExecutor().execute(req)
    assert result.ok is False
    assert result.detail.get("tools_open") is False
    assert "B3.0" in (result.error or "")


# ---------- QA-07 Scope ----------


def test_qa07_b3_package_has_no_docker_sdk_lifecycle() -> None:
    root = Path(__file__).resolve().parents[1] / "issue_fix_bot" / "platform" / "b3"
    # Look for real API/CLI invocations — not prose mentioning create/start/exec.
    forbidden = (
        "docker.from_env",
        "docker.DockerClient",
        "containers.run(",
        "containers.create(",
        '["docker", "create"',
        '["docker", "start"',
        '["docker", "exec"',
        "subprocess.run(",
        "import docker",
    )
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"{path.name} contains {needle}"
    import issue_fix_bot.platform.b3 as b3pkg

    assert not hasattr(b3pkg, "DockerToolExecutor")
    assert not hasattr(b3pkg, "create_container")
