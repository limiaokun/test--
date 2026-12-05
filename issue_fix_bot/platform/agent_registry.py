"""Builtin Agent Template seeds for the registry."""

from __future__ import annotations

from typing import Any

BUILTIN_AGENT_TEMPLATES: list[dict[str, Any]] = [
    {
        "slug": "coder",
        "name": "Coder",
        "role": "coder",
        "description": "Implement fixes and features; produce patches for Draft PR.",
        "prompt": (
            "You are a coding agent. Implement the assigned task with minimal, "
            "reviewable changes. Respect path policy and never touch secrets."
        ),
        "capabilities": ["code", "patch", "fix", "ci_fix"],
        "tools": ["read_file", "edit_file", "run_tests", "git_diff"],
        "max_steps": 40,
        "timeout_seconds": 1800,
    },
    {
        "slug": "reviewer",
        "name": "Reviewer",
        "role": "reviewer",
        "description": "Review pull requests and propose findings without merging.",
        "prompt": (
            "You are a PR reviewer. Focus on correctness, regressions, and risk. "
            "Do not approve or merge."
        ),
        "capabilities": ["review", "diff"],
        "tools": ["read_file", "git_diff"],
        "max_steps": 25,
        "timeout_seconds": 900,
    },
    {
        "slug": "planner",
        "name": "Planner",
        "role": "planner",
        "description": "Turn requirements and context into structured development plans.",
        "prompt": (
            "You are a planning agent. Produce goals, tasks, acceptance criteria, "
            "and risk notes. Do not modify repository files."
        ),
        "capabilities": ["plan", "risk"],
        "tools": ["read_file"],
        "max_steps": 20,
        "timeout_seconds": 600,
    },
    {
        "slug": "explainer",
        "name": "Explainer",
        "role": "explainer",
        "description": "Explain code and issues in comments without changing the repo.",
        "prompt": (
            "You are an explainer agent. Analyze and explain clearly. "
            "Do not modify files."
        ),
        "capabilities": ["explain", "readonly"],
        "tools": ["read_file"],
        "max_steps": 20,
        "timeout_seconds": 600,
    },
    {
        "slug": "tester",
        "name": "Tester",
        "role": "tester",
        "description": "Run and interpret tests; report failures with evidence.",
        "prompt": (
            "You are a tester agent. Run relevant tests, summarize failures, "
            "and avoid unrelated code changes."
        ),
        "capabilities": ["test", "quality"],
        "tools": ["read_file", "run_tests"],
        "max_steps": 30,
        "timeout_seconds": 1200,
    },
]
