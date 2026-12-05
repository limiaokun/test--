"""Lightweight Orchestrator: team planning from Development Plans."""

from __future__ import annotations

from typing import Any

# Hard limits (V1 defaults)
DEFAULT_MAX_AGENTS = 8
DEFAULT_MAX_REPLANS = 3
DEFAULT_MAX_CONCURRENCY = 3
DEFAULT_MAX_DEPTH = 5

_ROLE_ALIASES = {
    "coder": "coder",
    "developer": "coder",
    "implementer": "coder",
    "fix": "coder",
    "reviewer": "reviewer",
    "review": "reviewer",
    "planner": "planner",
    "plan": "planner",
    "explainer": "explainer",
    "explain": "explainer",
    "tester": "tester",
    "test": "tester",
    "qa": "tester",
}


def normalize_role(raw: str | None, *, title: str = "", description: str = "") -> str:
    blob = f"{raw or ''} {title} {description}".lower()
    if raw:
        key = raw.strip().lower()
        if key in _ROLE_ALIASES:
            return _ROLE_ALIASES[key]
    for marker, role in (
        ("review", "reviewer"),
        ("test", "tester"),
        ("explain", "explainer"),
        ("plan", "planner"),
        ("文档", "explainer"),
        ("docs", "explainer"),
    ):
        if marker in blob:
            return role
    return "coder"


def assign_parallel_groups(
    tasks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Assign parallel_group by dependency depth (independent roots share group 0)."""
    by_id = {t["id"]: t for t in tasks if t.get("id")}
    depth_cache: dict[str, int] = {}

    def depth(task_id: str, stack: set[str] | None = None) -> int:
        if task_id in depth_cache:
            return depth_cache[task_id]
        stack = stack or set()
        if task_id in stack:
            return 0
        task = by_id.get(task_id)
        if task is None:
            return 0
        deps = [d for d in (task.get("depends_on") or []) if d in by_id]
        if not deps:
            depth_cache[task_id] = 0
            return 0
        stack.add(task_id)
        value = 1 + max(depth(d, stack) for d in deps)
        stack.remove(task_id)
        depth_cache[task_id] = min(value, DEFAULT_MAX_DEPTH)
        return depth_cache[task_id]

    enriched: list[dict[str, Any]] = []
    for idx, task in enumerate(tasks):
        item = dict(task)
        tid = item.get("id") or f"anon-{idx}"
        item["_parallel_group"] = depth(tid) if item.get("id") else 0
        item["_sort_order"] = int(item.get("sort_order") or idx)
        enriched.append(item)
    enriched.sort(key=lambda t: (t["_parallel_group"], t["_sort_order"]))
    return enriched


def build_team_plan(
    *,
    plan: Any,
    plan_tasks: list[Any],
    templates_by_role: dict[str, Any],
    max_agents: int = DEFAULT_MAX_AGENTS,
) -> dict[str, Any]:
    """Match plan tasks to agent templates and produce a Team Plan structure."""
    raw_tasks = [
        {
            "id": t.id,
            "title": t.title,
            "description": t.description,
            "acceptance": t.acceptance,
            "suggested_role": t.suggested_role,
            "depends_on": list(t.depends_on or []),
            "affected_paths": list(t.affected_paths or []),
            "sort_order": t.sort_order,
        }
        for t in plan_tasks
    ]
    if not raw_tasks:
        # Fallback single coder assignment for empty plans
        raw_tasks = [
            {
                "id": None,
                "title": plan.title,
                "description": plan.goal,
                "acceptance": None,
                "suggested_role": "coder",
                "depends_on": [],
                "affected_paths": [],
                "sort_order": 0,
            }
        ]

    ordered = assign_parallel_groups(raw_tasks)
    if len(ordered) > max_agents:
        raise ValueError("max_agents_exceeded")

    members: list[dict[str, Any]] = []
    for item in ordered:
        role = normalize_role(
            item.get("suggested_role"),
            title=str(item.get("title") or ""),
            description=str(item.get("description") or ""),
        )
        template = templates_by_role.get(role) or templates_by_role.get("coder")
        if template is None:
            raise ValueError("no_matching_agent_template")
        members.append(
            {
                "plan_task_id": item.get("id"),
                "title": item.get("title"),
                "role": role,
                "template_id": template.id,
                "template_slug": template.slug,
                "parallel_group": item["_parallel_group"],
                "depends_on": item.get("depends_on") or [],
                "sort_order": item["_sort_order"],
            }
        )

    groups: dict[int, list[str]] = {}
    for m in members:
        groups.setdefault(int(m["parallel_group"]), []).append(
            m["plan_task_id"] or m["title"]
        )

    return {
        "plan_id": plan.id,
        "plan_title": plan.title,
        "risk_level": plan.risk_level,
        "policy_decision": plan.policy_decision,
        "members": members,
        "parallel_groups": [
            {"group": g, "items": items} for g, items in sorted(groups.items())
        ],
        "limits": {
            "max_agents": max_agents,
            "max_replans": DEFAULT_MAX_REPLANS,
            "max_concurrency": DEFAULT_MAX_CONCURRENCY,
            "max_depth": DEFAULT_MAX_DEPTH,
        },
    }
