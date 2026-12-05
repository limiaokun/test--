"""P8 Workflow Engine: schema validation + orchestration materialization."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from issue_fix_bot.platform.store import (
    PlatformStore,
    WorkflowRunRow,
    WorkflowStepRow,
)

ALLOWED_NODE_KINDS = {"agent", "approval", "quality", "delivery", "end"}
_RUN_TRANSITIONS = {
    "start": {"CREATED": "RUNNING"},
    "pause": {"RUNNING": "PAUSED", "WAITING_APPROVAL": "PAUSED"},
    "resume": {"PAUSED": "RUNNING", "WAITING_APPROVAL": "RUNNING"},
    "cancel": {
        "CREATED": "CANCELLED",
        "RUNNING": "CANCELLED",
        "PAUSED": "CANCELLED",
        "WAITING_APPROVAL": "CANCELLED",
    },
}


@dataclass(frozen=True)
class WorkflowBundle:
    run: WorkflowRunRow
    steps: list[WorkflowStepRow]
    schema: dict[str, Any]


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def validate_workflow_schema(schema: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(schema, dict):
        raise ValueError("workflow_schema_invalid")
    nodes = schema.get("nodes")
    edges = schema.get("edges")
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("workflow_nodes_required")
    if not isinstance(edges, list):
        raise ValueError("workflow_edges_invalid")

    node_ids: set[str] = set()
    for raw in nodes:
        if not isinstance(raw, dict):
            raise ValueError("workflow_node_invalid")
        node_id = str(raw.get("id") or "").strip()
        kind = str(raw.get("kind") or "").strip()
        if not node_id:
            raise ValueError("workflow_node_id_required")
        if node_id in node_ids:
            raise ValueError("workflow_node_id_duplicate")
        if kind not in ALLOWED_NODE_KINDS:
            raise ValueError(f"workflow_node_kind_invalid:{kind}")
        if kind == "agent" and not (
            raw.get("assignment_id") or raw.get("role") or raw.get("agent_instance_id")
        ):
            raise ValueError("workflow_agent_node_incomplete")
        node_ids.add(node_id)

    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError("workflow_edge_invalid")
        src = str(edge.get("from") or "").strip()
        dst = str(edge.get("to") or "").strip()
        if src not in node_ids or dst not in node_ids:
            raise ValueError("workflow_edge_unknown_node")

    return {
        "nodes": [
            {
                "id": str(n["id"]).strip(),
                "kind": str(n["kind"]).strip(),
                "role": n.get("role"),
                "assignment_id": n.get("assignment_id"),
                "agent_instance_id": n.get("agent_instance_id"),
                "label": n.get("label"),
            }
            for n in nodes
        ],
        "edges": [
            {"from": str(e["from"]).strip(), "to": str(e["to"]).strip()}
            for e in edges
        ],
    }


def build_schema_from_orchestration(
    store: PlatformStore,
    *,
    tenant_id: int,
    orchestration_run_id: str,
) -> dict[str, Any]:
    orch = store.get_orchestration_run(
        tenant_id=tenant_id, run_id=orchestration_run_id
    )
    if orch is None:
        raise ValueError("orchestration_not_found")
    assignments = store.list_orchestration_assignments(
        tenant_id=tenant_id, run_id=orch.id
    )
    if not assignments:
        raise ValueError("orchestration_assignments_empty")

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    prev: str | None = None

    plan = None
    if orch.plan_id:
        plan = store.get_development_plan(tenant_id=tenant_id, plan_id=orch.plan_id)
    needs_approval = bool(
        plan
        and (
            plan.status == "AWAITING_APPROVAL"
            or (plan.risk_level or "").lower() in {"high", "critical"}
            or plan.policy_decision == "REQUIRE_APPROVAL"
        )
    )
    if needs_approval:
        node_id = "approval_1"
        nodes.append(
            {
                "id": node_id,
                "kind": "approval",
                "label": "Plan approval gate",
            }
        )
        prev = node_id

    for index, assignment in enumerate(assignments, start=1):
        node_id = f"agent_{index}"
        nodes.append(
            {
                "id": node_id,
                "kind": "agent",
                "role": assignment.role,
                "assignment_id": assignment.id,
                "agent_instance_id": assignment.agent_instance_id,
                "label": assignment.role or assignment.id,
            }
        )
        if prev is not None:
            edges.append({"from": prev, "to": node_id})
        prev = node_id

    for kind, node_id, label in (
        ("quality", "quality_1", "Quality gate"),
        ("delivery", "delivery_1", "Draft PR delivery"),
        ("end", "end_1", "Done"),
    ):
        nodes.append({"id": node_id, "kind": kind, "label": label})
        if prev is not None:
            edges.append({"from": prev, "to": node_id})
        prev = node_id

    return validate_workflow_schema({"nodes": nodes, "edges": edges})


def create_workflow_from_orchestration(
    store: PlatformStore,
    *,
    tenant_id: int,
    orchestration_run_id: str,
    created_by: int | None = None,
    name: str | None = None,
) -> WorkflowBundle:
    schema = build_schema_from_orchestration(
        store, tenant_id=tenant_id, orchestration_run_id=orchestration_run_id
    )
    orch = store.get_orchestration_run(
        tenant_id=tenant_id, run_id=orchestration_run_id
    )
    assert orch is not None
    title = name or f"Workflow for {orch.id}"
    definition, version = store.create_workflow_definition(
        tenant_id=tenant_id,
        name=title,
        slug=f"orch-{orch.id[-10:]}",
        description=f"Materialized from orchestration {orch.id}",
        schema=schema,
        created_by=created_by,
    )
    run, steps = store.create_workflow_run(
        tenant_id=tenant_id,
        definition_id=definition.id,
        version_id=version.id,
        orchestration_run_id=orch.id,
        schema=schema,
        created_by=created_by,
    )
    return WorkflowBundle(run=run, steps=steps, schema=schema)


def transition_workflow_run(
    store: PlatformStore,
    *,
    tenant_id: int,
    run_id: str,
    action: str,
) -> WorkflowBundle:
    run = store.get_workflow_run(tenant_id=tenant_id, run_id=run_id)
    if run is None:
        raise ValueError("workflow_not_found")
    mapping = _RUN_TRANSITIONS.get(action)
    if mapping is None:
        raise ValueError("workflow_action_invalid")
    next_status = mapping.get(run.status)
    if next_status is None:
        raise ValueError("workflow_transition_invalid")

    now = _now()
    started_at = run.started_at
    finished_at = run.finished_at
    current_step_id = run.current_step_id
    if action == "start":
        started_at = started_at or now
        steps = store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id)
        pending = next((s for s in steps if s.status == "PENDING"), None)
        if pending is None:
            raise ValueError("workflow_no_pending_step")
        activated = _activate_step(store, tenant_id=tenant_id, step=pending)
        current_step_id = activated.id
        if activated.status == "WAITING_APPROVAL":
            next_status = "WAITING_APPROVAL"
    elif action == "cancel":
        finished_at = now
        store.cancel_pending_workflow_steps(tenant_id=tenant_id, run_id=run.id)
    elif action == "resume" and run.status == "WAITING_APPROVAL":
        # Resume after approval: complete the waiting approval step then continue.
        steps = store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id)
        waiting = next(
            (s for s in steps if s.status == "WAITING_APPROVAL"), None
        )
        if waiting is not None:
            store.update_workflow_step(
                tenant_id=tenant_id,
                step_id=waiting.id,
                status="SUCCEEDED",
                finished_at=now,
            )
            nxt = _next_pending_step(store, tenant_id=tenant_id, run_id=run.id)
            if nxt is None:
                next_status = "SUCCEEDED"
                finished_at = now
                current_step_id = waiting.id
            else:
                activated = _activate_step(store, tenant_id=tenant_id, step=nxt)
                current_step_id = activated.id
                if activated.status == "WAITING_APPROVAL":
                    next_status = "WAITING_APPROVAL"
                else:
                    next_status = "RUNNING"

    updated = store.update_workflow_run(
        tenant_id=tenant_id,
        run_id=run.id,
        status=next_status,
        current_step_id=current_step_id,
        started_at=started_at,
        finished_at=finished_at,
        detail={**run.detail, "last_action": action},
    )
    assert updated is not None
    steps = store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id)
    version = store.get_workflow_version(
        tenant_id=tenant_id, version_id=updated.version_id
    )
    schema = version.schema if version else {}
    return WorkflowBundle(run=updated, steps=steps, schema=schema)


def advance_workflow_run(
    store: PlatformStore,
    *,
    tenant_id: int,
    run_id: str,
    fail: bool = False,
    error: str | None = None,
) -> WorkflowBundle:
    run = store.get_workflow_run(tenant_id=tenant_id, run_id=run_id)
    if run is None:
        raise ValueError("workflow_not_found")
    if run.status not in {"RUNNING", "WAITING_APPROVAL"}:
        raise ValueError("workflow_not_advancable")

    steps = store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id)
    current = None
    if run.current_step_id:
        current = next((s for s in steps if s.id == run.current_step_id), None)
    if current is None:
        current = next(
            (s for s in steps if s.status in {"RUNNING", "WAITING_APPROVAL"}),
            None,
        )
    if current is None:
        raise ValueError("workflow_no_active_step")

    now = _now()
    if fail:
        store.update_workflow_step(
            tenant_id=tenant_id,
            step_id=current.id,
            status="FAILED",
            error=error or "step_failed",
            finished_at=now,
        )
        updated = store.update_workflow_run(
            tenant_id=tenant_id,
            run_id=run.id,
            status="FAILED",
            error=error or "step_failed",
            finished_at=now,
            current_step_id=current.id,
        )
        assert updated is not None
        return WorkflowBundle(
            run=updated,
            steps=store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id),
            schema={},
        )

    if current.kind == "approval" and current.status == "WAITING_APPROVAL":
        raise ValueError("workflow_waiting_approval")

    store.update_workflow_step(
        tenant_id=tenant_id,
        step_id=current.id,
        status="SUCCEEDED",
        finished_at=now,
    )

    if current.kind == "end":
        updated = store.update_workflow_run(
            tenant_id=tenant_id,
            run_id=run.id,
            status="SUCCEEDED",
            finished_at=now,
            current_step_id=current.id,
        )
        assert updated is not None
        return WorkflowBundle(
            run=updated,
            steps=store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id),
            schema={},
        )

    nxt = _next_pending_step(store, tenant_id=tenant_id, run_id=run.id)
    if nxt is None:
        updated = store.update_workflow_run(
            tenant_id=tenant_id,
            run_id=run.id,
            status="SUCCEEDED",
            finished_at=now,
            current_step_id=current.id,
        )
        assert updated is not None
        return WorkflowBundle(
            run=updated,
            steps=store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id),
            schema={},
        )

    activated = _activate_step(store, tenant_id=tenant_id, step=nxt)
    run_status = (
        "WAITING_APPROVAL" if activated.status == "WAITING_APPROVAL" else "RUNNING"
    )
    updated = store.update_workflow_run(
        tenant_id=tenant_id,
        run_id=run.id,
        status=run_status,
        current_step_id=activated.id,
    )
    assert updated is not None
    version = store.get_workflow_version(
        tenant_id=tenant_id, version_id=updated.version_id
    )
    return WorkflowBundle(
        run=updated,
        steps=store.list_workflow_steps(tenant_id=tenant_id, run_id=run.id),
        schema=version.schema if version else {},
    )


def _next_pending_step(
    store: PlatformStore, *, tenant_id: int, run_id: str
) -> WorkflowStepRow | None:
    steps = store.list_workflow_steps(tenant_id=tenant_id, run_id=run_id)
    return next((s for s in steps if s.status == "PENDING"), None)


def _activate_step(
    store: PlatformStore, *, tenant_id: int, step: WorkflowStepRow
) -> WorkflowStepRow:
    now = _now()
    if step.kind == "approval":
        status = "WAITING_APPROVAL"
    elif step.kind == "end":
        # End auto-succeeds when activated via advance of previous; keep RUNNING marker.
        status = "RUNNING"
    else:
        status = "RUNNING"
    updated = store.update_workflow_step(
        tenant_id=tenant_id,
        step_id=step.id,
        status=status,
        started_at=now,
    )
    assert updated is not None
    return updated
