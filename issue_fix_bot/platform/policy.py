"""Policy Engine for plan risk assessment and decision outcomes."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

# Highest wins.
_RISK_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

_CRITICAL_PATH_MARKERS = (
    ".env",
    "credentials",
    "secrets",
    "id_rsa",
    ".pem",
    "kubeconfig",
)
_CRITICAL_TEXT_MARKERS = (
    "production deploy",
    "prod deploy",
    "exfiltrat",
    "bypass security",
    "disable auth",
    "drop database",
    "rm -rf",
)

_HIGH_PATH_MARKERS = (
    "auth",
    "oauth",
    "permission",
    "migration",
    "migrations",
    "security",
    "firewall",
    "payment",
    "billing",
)
_HIGH_TEXT_MARKERS = (
    "authentication",
    "authorization",
    "privilege",
    "schema migration",
    "destructive",
    "security",
    "payment",
)

_LOW_PATH_MARKERS = (
    "readme",
    "docs/",
    ".md",
    "css",
    "style",
    "copy",
    "i18n",
    "locale",
)
_LOW_TEXT_MARKERS = (
    "typo",
    "wording",
    "copy update",
    "documentation",
    "docs only",
    "css",
    "ui polish",
)


@dataclass(frozen=True)
class PolicyAssessment:
    risk_level: str
    policy_decision: str  # ALLOW | DENY | REQUIRE_APPROVAL | PAUSE
    reason: str
    confidence: float
    evidence: list[dict[str, Any]]


def evaluate_plan_risk(
    *,
    title: str,
    goal: str | None = None,
    scope: str | None = None,
    tech_approach: str | None = None,
    affected_paths: Iterable[str] | None = None,
) -> PolicyAssessment:
    """Rule-based risk evaluation. Critical is denied; high requires approval."""
    paths = [p.strip().replace("\\", "/") for p in (affected_paths or []) if p and p.strip()]
    blob = " ".join(
        part for part in (title, goal or "", scope or "", tech_approach or "") if part
    ).lower()
    evidence: list[dict[str, Any]] = []
    level = "medium"
    reason = "Default medium risk for ordinary feature/business changes."

    for path in paths:
        lowered = path.lower()
        if any(m in lowered for m in _CRITICAL_PATH_MARKERS) or lowered.startswith(".git/"):
            level = _max_risk(level, "critical")
            evidence.append({"rule": "critical_path", "path": path})
        elif any(m in lowered for m in _HIGH_PATH_MARKERS):
            level = _max_risk(level, "high")
            evidence.append({"rule": "high_path", "path": path})
        elif any(m in lowered for m in _LOW_PATH_MARKERS):
            # only promote to low if still at default medium and no stronger signals later
            evidence.append({"rule": "low_path", "path": path})

    for marker in _CRITICAL_TEXT_MARKERS:
        if marker in blob:
            level = _max_risk(level, "critical")
            evidence.append({"rule": "critical_text", "marker": marker})
    for marker in _HIGH_TEXT_MARKERS:
        if marker in blob:
            level = _max_risk(level, "high")
            evidence.append({"rule": "high_text", "marker": marker})

    if (
        level == "medium"
        and paths
        and all(any(m in p.lower() for m in _LOW_PATH_MARKERS) for p in paths)
    ):
        level = "low"
        reason = "All affected paths look like docs/UI/copy-only changes."
    elif level == "medium" and any(m in blob for m in _LOW_TEXT_MARKERS) and not paths:
        level = "low"
        reason = "Description indicates documentation or low-impact UI polish."

    if level == "critical":
        decision = "DENY"
        reason = "Critical risk: secrets/production/security bypass — V1 auto-exec denied."
        confidence = 0.95
    elif level == "high":
        decision = "REQUIRE_APPROVAL"
        reason = "High risk: auth/security/migration-sensitive changes need human approval."
        confidence = 0.85
    elif level == "low":
        decision = "ALLOW"
        reason = (
            reason
            if "docs/UI" in reason or "documentation" in reason
            else ("Low risk: eligible for automatic execution preparation.")
        )
        confidence = 0.8
    else:
        decision = "ALLOW"
        reason = "Medium risk: auto-prepare allowed under path/budget/test constraints."
        confidence = 0.7

    if not evidence:
        evidence.append({"rule": "default", "risk_level": level})

    return PolicyAssessment(
        risk_level=level,
        policy_decision=decision,
        reason=reason,
        confidence=confidence,
        evidence=evidence,
    )


def _max_risk(current: str, candidate: str) -> str:
    if _RISK_RANK.get(candidate, 0) > _RISK_RANK.get(current, 0):
        return candidate
    return current
