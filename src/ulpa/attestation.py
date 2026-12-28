"""Fail-closed bridge from ULPA numeric events to signed GateOne SCAR.

A truthy signature field is not proof of authenticity. VERIFIED is emitted only
when an independently supplied verifier validates the exact event returned by
the SCAR sink. No private keys are stored or generated in this package.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Callable, Mapping, Protocol, runtime_checkable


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
    hash_algorithm: str | None = None
    signature_present: bool = False


@runtime_checkable
class SignedSCARSink(Protocol):
    """Minimal append contract implemented by a device-owned GateOne sink."""

    def append_event(
        self,
        event_type: str,
        *,
        actor: str,
        metadata: Mapping[str, Any],
        capability_id: str | None = None,
        memory_hash: str | None = None,
    ) -> Any: ...


AttestationVerifier = Callable[[Any], bool]


def _numeric_metadata(event_mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Project only allowlisted numeric accounting and opaque provenance fields."""
    allowed = (
        "event_id", "observed_at", "invocation_ref", "question_ref",
        "provider", "model", "event_type", "invocation_status",
        "evidence_status", "input_tokens", "output_tokens",
        "cached_input_tokens", "discarded_tokens", "correction_tokens",
        "reply_count", "retry_count", "cost_microunits", "currency",
        "measurement_source", "evidence_ref", "evidence_granularity",
        "billing_evidence_kind", "billing_evidence_ref", "entry_hash", "prev_hash",
        "identity_id", "lane", "amount_minor_units", "evidence_class",
        "verification_status", "domain", "unit",
    )
    return {key: event_mapping[key] for key in allowed if key in event_mapping}


def attest_numeric_event(
    sink: SignedSCARSink | None,
    event_mapping: Mapping[str, Any],
    verifier: AttestationVerifier | None = None,
) -> AttestationReceipt:
    """Append and independently verify one numeric event.

    No sink => NOT_RUN. A configured sink without an independent verifier =>
    BLOCKED and does not append. Append/verification errors => FAILED.
    A non-empty signature alone can never produce VERIFIED.
    """
    if sink is None:
        return AttestationReceipt(
            status=AttestationStatus.NOT_RUN,
            reason="no signed SCAR sink configured",
        )
    if not callable(getattr(sink, "append_event", None)):
        return AttestationReceipt(
            status=AttestationStatus.BLOCKED,
            reason="sink does not implement append_event contract",
        )
    if verifier is None or not callable(verifier):
        return AttestationReceipt(
            status=AttestationStatus.BLOCKED,
            reason="independent SCAR signature verifier is not configured; append withheld",
        )

    metadata = _numeric_metadata(event_mapping)
    try:
        event_type = "ULPA_FINANCIAL_EVENT" if "identity_id" in event_mapping else "ULPA_PROVIDER_INVOCATION"
        event = sink.append_event(
            event_type,
            actor="DEVICE",
            metadata=metadata,
        )
        sequence = getattr(event, "sequence", None)
        event_hash = getattr(event, "event_hash", None)
        signature = getattr(event, "signature", None)
        hash_algorithm = getattr(event, "hash_algorithm", None)
        receipt_fields = {
            "sequence": sequence if isinstance(sequence, int) and not isinstance(sequence, bool) else None,
            "event_hash": event_hash if isinstance(event_hash, str) else None,
            "hash_algorithm": hash_algorithm if isinstance(hash_algorithm, str) else None,
            "signature_present": bool(signature),
        }
        if hash_algorithm != "BLAKE3-512":
            return AttestationReceipt(
                status=AttestationStatus.FAILED,
                reason="SCAR sink returned an unsupported hash profile; expected BLAKE3-512",
                **receipt_fields,
            )
        if not isinstance(event_hash, str) or re.fullmatch(r"[0-9a-f]{128}", event_hash) is None:
            return AttestationReceipt(
                status=AttestationStatus.FAILED,
                reason="SCAR sink did not return a 512-bit lowercase hexadecimal BLAKE3 digest",
                **receipt_fields,
            )
        if not signature:
            return AttestationReceipt(
                status=AttestationStatus.FAILED,
                reason="SCAR sink returned an event without signature material",
                **receipt_fields,
            )
        if verifier(event) is not True:
            return AttestationReceipt(
                status=AttestationStatus.FAILED,
                reason="independent SCAR signature verification did not return True",
                **receipt_fields,
            )
        return AttestationReceipt(
            status=AttestationStatus.VERIFIED,
            reason="SCAR event independently verified",
            **receipt_fields,
        )
    except Exception as exc:
        return AttestationReceipt(
            status=AttestationStatus.FAILED,
            reason=f"SCAR append or verification failed: {type(exc).__name__}: {exc}",
        )


def try_load_gateone_persistent_ledger(
    *,
    identity_id: str,
    storage_path: str,
    root_of_trust: Any,
) -> SignedSCARSink | None:
    """Construct GateOne's durable ledger when installed; never create keys."""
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

def attest_financial_event(sink, financial_event, verifier=None):
    """SCAR attestation for a financial event; absent real signer remains NOT_RUN/BLOCKED."""
    from .financial import FinancialEvent
    if not isinstance(financial_event, FinancialEvent):
        return AttestationReceipt(AttestationStatus.BLOCKED, "not a validated financial event")
    mapping = financial_event.to_mapping()
    return attest_numeric_event(sink, mapping, verifier)
