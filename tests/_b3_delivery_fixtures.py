"""Test-only helper: bind a SUCCEEDED Attempt triple for Apply fixtures.

Not a product Apply bypass — only seeds DB rows for tests.
"""

from __future__ import annotations

from issue_fix_bot.platform.b3.claim import claim_attempt
from issue_fix_bot.platform.b3.permit import mark_attempt_running, mark_attempt_terminal
from issue_fix_bot.platform.b3.repository import B3Repository
from issue_fix_bot.platform.store import PlatformStore


def bind_succeeded_delivery_attempt(
    store: PlatformStore,
    *,
    tenant_id: int,
    execution_id: str,
    generation: int = 1,
    workspace_key: str | None = None,
    worker_id: str = "test-delivery",
) -> tuple[str, int]:
    """Create PENDING→CLAIMED→RUNNING→SUCCEEDED attempt; return (attempt_id, generation)."""
    repo = B3Repository(store.db)
    ws = workspace_key or f"ws/delivery/{execution_id}"
    repo.upsert_workspace(workspace_key=ws, tenant_id=tenant_id)
    att = repo.create_execution_attempt(
        tenant_id=tenant_id,
        execution_id=execution_id,
        attempt_generation=generation,
        workspace_key=ws,
    )
    claim = claim_attempt(
        store.db,
        attempt_id=att.id,
        expected_generation=generation,
        worker_id=worker_id,
    )
    assert claim.ok, claim.error
    mark_attempt_running(
        store.db, attempt_id=att.id, expected_generation=generation
    )
    mark_attempt_terminal(
        store.db,
        attempt_id=att.id,
        expected_generation=generation,
        status="SUCCEEDED",
    )
    return att.id, generation
