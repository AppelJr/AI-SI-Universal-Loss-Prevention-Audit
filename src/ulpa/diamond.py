"""Fail-closed five-dimension gate for invocation-level audit claims."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from .contracts import AuditEvent, EvidenceGranularity, EvidenceStatus


class AuditDimension(StrEnum):
    IDENTITY = "identity"
    TEMPORAL = "temporal"
    CONTEXT = "context"
    PROVENANCE = "provenance"
    AUTHORITY = "authority"


@dataclass(frozen=True, slots=True)
class DiamondDecision:
    accepted: bool
    passed: tuple[AuditDimension, ...]
    failed_dimension: AuditDimension | None = None
    reason: str | None = None


def verify_invocation(event: AuditEvent) -> DiamondDecision:
    """Verify an event in identity -> temporal -> context -> provenance -> authority order."""
    try:
        UUID(event.event_id)
        if not event.invocation_ref or not event.question_ref:
            return DiamondDecision(False, (), AuditDimension.IDENTITY, "missing correlation identity")
    except (TypeError, ValueError, AttributeError):
        return DiamondDecision(False, (), AuditDimension.IDENTITY, "invalid event identity")

    passed = [AuditDimension.IDENTITY]
    try:
        timestamp = datetime.fromisoformat(event.observed_at.replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError("timezone missing")
    except (ValueError, AttributeError):
        return DiamondDecision(False, tuple(passed), AuditDimension.TEMPORAL, "invalid timestamp")
    passed.append(AuditDimension.TEMPORAL)

    if not event.provider or not event.model or not event.event_type:
        return DiamondDecision(False, tuple(passed), AuditDimension.CONTEXT, "incomplete model context")
    passed.append(AuditDimension.CONTEXT)

    if (
        event.evidence_granularity != EvidenceGranularity.INVOCATION
        or not event.measurement_source
        or not event.evidence_ref
    ):
        return DiamondDecision(
            False, tuple(passed), AuditDimension.PROVENANCE,
            "invocation-level source evidence is required",
        )
    passed.append(AuditDimension.PROVENANCE)

    if event.evidence_status != EvidenceStatus.VERIFIED:
        return DiamondDecision(
            False, tuple(passed), AuditDimension.AUTHORITY,
            "provider evidence is not verified",
        )
    passed.append(AuditDimension.AUTHORITY)
    return DiamondDecision(True, tuple(passed))
