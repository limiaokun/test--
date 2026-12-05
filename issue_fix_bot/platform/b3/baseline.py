"""Baseline Inspector + tools_armed gate (no real Docker inspect in B3.1a)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from issue_fix_bot.platform.b3.permit import PermitError, set_tools_armed
from issue_fix_bot.platform.db import PlatformDB

# Architecture-required checks. Missing evidence ⇒ fail-closed.
REQUIRED_CHECKS = (
    "non_root",
    "cap_drop_all",
    "no_new_privileges",
    "not_privileged",
    "no_docker_sock",
    "read_only_rootfs",
    "restricted_tmpfs",
    "workspace_whitelist_mount",
    "seccomp_not_unconfined",
    "pinned_image_ref",
    "network_none",
    "no_long_lived_credentials",
)

OPTIONAL_PLATFORM_CHECKS = ("apparmor_or_selinux",)


@dataclass(frozen=True)
class BaselineCheckResult:
    name: str
    passed: bool
    evidence: str | None = None
    required: bool = True


@dataclass(frozen=True)
class BaselineReport:
    ok: bool
    checks: list[BaselineCheckResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "checks": [
                {
                    "name": c.name,
                    "passed": c.passed,
                    "evidence": c.evidence,
                    "required": c.required,
                }
                for c in self.checks
            ],
        }


def inspect_baseline_from_evidence(evidence: dict[str, Any]) -> BaselineReport:
    """Evaluate structured evidence. Does NOT accept client baseline_passed=true.

    B3.1a: evidence is constructed by tests/trusted path — not live docker inspect.
    """
    if evidence.get("baseline_passed") is True and set(evidence.keys()) <= {
        "baseline_passed"
    }:
        return BaselineReport(
            ok=False,
            errors=["client_baseline_passed_forbidden"],
        )

    checks: list[BaselineCheckResult] = []
    errors: list[str] = []

    for name in REQUIRED_CHECKS:
        raw = evidence.get(name)
        if raw is None:
            checks.append(
                BaselineCheckResult(name=name, passed=False, evidence=None, required=True)
            )
            errors.append(f"missing_evidence:{name}")
            continue
        if isinstance(raw, dict):
            passed = bool(raw.get("passed"))
            ev = str(raw.get("evidence") or raw)
        else:
            passed = bool(raw)
            ev = str(raw)
        checks.append(
            BaselineCheckResult(name=name, passed=passed, evidence=ev, required=True)
        )
        if not passed:
            errors.append(f"failed:{name}")

    for name in OPTIONAL_PLATFORM_CHECKS:
        if name not in evidence:
            continue
        raw = evidence[name]
        passed = bool(raw.get("passed") if isinstance(raw, dict) else raw)
        checks.append(
            BaselineCheckResult(
                name=name,
                passed=passed,
                evidence=str(raw),
                required=False,
            )
        )

    return BaselineReport(ok=len(errors) == 0, checks=checks, errors=errors)


def arm_attempt_after_baseline(
    db: PlatformDB,
    *,
    attempt_id: str,
    expected_generation: int,
    evidence: dict[str, Any],
    auditor: Callable[..., None] | None = None,
) -> tuple[BaselineReport, Any]:
    """Run inspector; arm only if report.ok. Never trust request.baseline_passed."""
    if "baseline_passed" in evidence and evidence.get("baseline_passed") is True:
        # Strip forbidden shortcut — still require full evidence keys
        evidence = {k: v for k, v in evidence.items() if k != "baseline_passed"}

    report = inspect_baseline_from_evidence(evidence)
    if not report.ok:
        # Ensure disarmed
        try:
            set_tools_armed(
                db,
                attempt_id=attempt_id,
                expected_generation=expected_generation,
                armed=False,
                auditor=auditor,
                audit_detail={"report": report.as_dict(), "armed": False},
            )
        except PermitError:
            pass
        return report, None

    attempt = set_tools_armed(
        db,
        attempt_id=attempt_id,
        expected_generation=expected_generation,
        armed=True,
        auditor=auditor,
        audit_detail={"report": report.as_dict(), "armed": True},
    )
    return report, attempt


def refuse_tool_if_not_armed(*, tools_armed: bool) -> None:
    if not tools_armed:
        raise PermitError("tools_not_armed", "Baseline gate: tools_armed=false")
