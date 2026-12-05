"""Artifact delivery triple validation before B2 Apply (does not change B2 policy)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from issue_fix_bot.platform.b3.dbutil import immediate_transaction
from issue_fix_bot.platform.b3.permit import PermitError
from issue_fix_bot.platform.db import PlatformDB

_REJECT_ATTEMPT_STATUSES = frozenset(
    {
        "FAILED",
        "CANCELLED",
        "TIMED_OUT",
        "STOP_FAILED",
        "RECLAIMING",
        "PENDING",
        "CLAIMED",
        "PROVISIONING",
        "RUNNING",  # must be SUCCEEDED to deliver
    }
)


@dataclass(frozen=True)
class ArtifactTriple:
    execution_id: str
    attempt_id: str
    attempt_generation: int


@dataclass(frozen=True)
class ArtifactGateResult:
    ok: bool
    error: str | None = None
    attempt_status: str | None = None


def extract_triple_from_patch(patch: Any) -> ArtifactTriple | None:
    """Read triple from IntegrationPatchRow-like object. Missing → None (reject)."""
    execution_id = getattr(patch, "agent_execution_id", None)
    attempt_id = getattr(patch, "attempt_id", None)
    gen = getattr(patch, "attempt_generation", None)
    if not execution_id or not attempt_id or gen is None:
        return None
    try:
        return ArtifactTriple(
            execution_id=str(execution_id),
            attempt_id=str(attempt_id),
            attempt_generation=int(gen),
        )
    except (TypeError, ValueError):
        return None


def validate_artifact_for_apply(
    db: PlatformDB,
    *,
    triple: ArtifactTriple | None,
    current_delivery_attempt_id: str | None = None,
) -> ArtifactGateResult:
    """Reject missing/old/failed triples. SUCCEEDED + matching generation required."""
    if triple is None:
        return ArtifactGateResult(ok=False, error="missing_artifact_triple")

    with immediate_transaction(db) as conn:
        att = conn.execute(
            "SELECT * FROM execution_attempts WHERE id = ?",
            (triple.attempt_id,),
        ).fetchone()
        if att is None:
            return ArtifactGateResult(ok=False, error="attempt_not_found")
        if str(att["execution_id"]) != triple.execution_id:
            return ArtifactGateResult(ok=False, error="execution_mismatch")
        if int(att["attempt_generation"]) != int(triple.attempt_generation):
            return ArtifactGateResult(ok=False, error="generation_mismatch")
        status = str(att["status"])
        if status != "SUCCEEDED":
            return ArtifactGateResult(
                ok=False, error=f"attempt_not_succeeded:{status}", attempt_status=status
            )
        if current_delivery_attempt_id and current_delivery_attempt_id != triple.attempt_id:
            return ArtifactGateResult(ok=False, error="not_current_delivery_attempt")
        return ArtifactGateResult(ok=True, attempt_status=status)


def assert_artifacts_deliverable(
    db: PlatformDB,
    patches: list[Any],
    *,
    current_delivery_attempt_id: str | None = None,
) -> None:
    """Raise PermitError if any pending formal patch fails the gate."""
    for patch in patches:
        status = getattr(patch, "status", None)
        if status not in {None, "PENDING", "VALIDATED"}:
            # Already applied / rejected paths handled by B2
            if status in {"APPLIED", "REJECTED", "INVALID"}:
                continue
        triple = extract_triple_from_patch(patch)
        # Historical patches without triple: default reject when entering B3 gate
        result = validate_artifact_for_apply(
            db,
            triple=triple,
            current_delivery_attempt_id=current_delivery_attempt_id,
        )
        if not result.ok:
            raise PermitError(
                "artifact_gate_rejected",
                f"patch={getattr(patch, 'id', '?')} reason={result.error}",
            )
