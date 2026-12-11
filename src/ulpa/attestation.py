"""SCAR attestation sink contract for ULPA numeric events.

This module defines the fail-closed bridge between ULPA's hash-chain ledger
and an external signed SCAR ledger (gateone SCARLedger / PersistentSCARLedger).

Rules:
- Numeric accounting stays in HashChainLedger.
- Cryptographic attestation is a separate gate.
- No private keys are stored or generated here.
- Missing sink / missing keys / missing gateone package => NOT_RUN, never PASS.
- No mocks, no FakeOQS, no simulated signatures.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping, Protocol, runtime_checkable


class AttestationStatus(StrEnum):
    NOT_RUN = "NOT_RUN"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True, slots=True)
class AttestationReceipt:
    status: AttestationStatus
    reason: str
    sequence: int | None = None
    event_hash: str | None = None
    signature_present: bool = False


@runtime_checkable
class SignedSCARSink(Protocol):
    """Minimal contract matching gateone SCARLedger.append_event surface.

    Implementations must:
    - require a real RootOfTrust / signing key outside this package
    - append a hash-chained, signed event
    - fail closed on missing keys or integrity errors
    """

    def append_event(
        self,
        event_type: str,
        *,
        actor: str,
        metadata: Mapping[str, Any],
        capability_id: str | None = None,
        memory_hash: str | None = None,
    ) -> Any: ...


def _numeric_metadata(event_mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Strip to allowlisted numeric / reference fields only. No content."""
    allowed = (
        "event_id",
        "observed_at",
        "invocation_ref",
        "question_ref",
        "provider",
        "model",
        "event_type",
        "invocation_status",
        "evidence_status",
        "input_tokens",
        "output_tokens",
        "cached_input_tokens",
        "discarded_tokens",
        "correction_tokens",
        "reply_count",
        "retry_count",
        "cost_microunits",
        "currency",
        "measurement_source",
        "evidence_ref",
        "evidence_granularity",
        "billing_evidence_kind",
        "billing_evidence_ref",
        "entry_hash",
        "prev_hash",
    )
    return {k: event_mapping[k] for k in allowed if k in event_mapping}


def attest_numeric_event(
    sink: SignedSCARSink | None,
    event_mapping: Mapping[str, Any],
) -> AttestationReceipt:
    """Push one ULPA numeric event into a signed SCAR sink.

    Returns NOT_RUN when no sink is configured.
    Returns FAILED when the sink raises.
    Never invents a signature or marks PASS without the sink succeeding.
    """
    if sink is None:
        return AttestationReceipt(
            status=AttestationStatus.NOT_RUN,
            reason="no signed SCAR sink configured",
        )
    if not isinstance(sink, SignedSCARSink) and not hasattr(sink, "append_event"):
        return AttestationReceipt(
            status=AttestationStatus.BLOCKED,
            reason="sink does not implement append_event contract",
        )
    metadata = _numeric_metadata(event_mapping)
    try:
        event = sink.append_event(
            "ULPA_PROVIDER_INVOCATION",
            actor="DEVICE",
            metadata=metadata,
        )
    except Exception as exc:  # fail closed; do not swallow as PASS
        return AttestationReceipt(
            status=AttestationStatus.FAILED,
            reason=f"signed SCAR append failed: {exc}",
        )
    sequence = getattr(event, "sequence", None)
    event_hash = getattr(event, "event_hash", None)
    signature = getattr(event, "signature", None)
    if not signature:
        return AttestationReceipt(
            status=AttestationStatus.FAILED,
            reason="sink returned event without signature",
            sequence=sequence if isinstance(sequence, int) else None,
            event_hash=event_hash if isinstance(event_hash, str) else None,
            signature_present=False,
        )
    return AttestationReceipt(
        status=AttestationStatus.VERIFIED,
        reason="signed SCAR event appended",
        sequence=sequence if isinstance(sequence, int) else None,
        event_hash=event_hash if isinstance(event_hash, str) else None,
        signature_present=True,
    )


def try_load_gateone_persistent_ledger(
    *,
    identity_id: str,
    storage_path: str,
    root_of_trust: Any,
) -> SignedSCARSink | None:
    """Attempt to construct gateone PersistentSCARLedger.

    Returns None when gateone is not importable or construction fails.
    Caller must supply a real RootOfTrust; this function never fabricates keys.
    """
    try:
        from sovereignty_core.audit.persistent_scar import PersistentSCARLedger
    except ImportError:
        return None
    try:
        return PersistentSCARLedger(
            identity_id=identity_id,
            root_of_trust=root_of_trust,
            storage_path=storage_path,
        )
    except Exception:
        return None
