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

def verify_financial_event(event, ledger_identity: str) -> DiamondDecision:
    """Fail-closed identity gate for financial events; no cross-identity access."""
    from .financial import FinancialEvent, FinancialContractError
    if not isinstance(event, FinancialEvent):
        return DiamondDecision(False, (), AuditDimension.IDENTITY, "not a financial event")
    if event.identity_id != ledger_identity:
        return DiamondDecision(False, (), AuditDimension.IDENTITY, "financial identity/ledger binding mismatch")
    if event.amount_minor_units is not None and (not event.currency or not event.unit):
        return DiamondDecision(False, (AuditDimension.IDENTITY,), AuditDimension.CONTEXT, "numeric output missing unit")
    if event.verification_status.value in ("BLOCKED", "NOT_RUN", "UNVERIFIABLE"):
        return DiamondDecision(False, (AuditDimension.IDENTITY,), AuditDimension.AUTHORITY, event.verification_status.value)
    return DiamondDecision(True, tuple(AuditDimension))
