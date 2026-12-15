"""Provider Verification Adapter Interface v1.0.1

Read-only. One adapter family per provider. No provider is connected.
Aggregate evidence cannot verify an individual invocation.
No content retention. No silent model normalization.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .contracts import EvidenceGranularity


class EvidenceStatus(StrEnum):
    VERIFIED = "VERIFIED"
    PENDING = "PENDING"
    UNVERIFIABLE = "UNVERIFIABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class InvocationStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    QUARANTINE = "QUARANTINE"
    UNVERIFIABLE = "UNVERIFIABLE"
    PENDING = "PENDING"
    NOT_RUN = "NOT_RUN"


class EvidenceSourceKind(StrEnum):
    PROVIDER_RESPONSE = "PROVIDER_RESPONSE"
    PROVIDER_USAGE_EXPORT = "PROVIDER_USAGE_EXPORT"
    PROVIDER_BILLING_EXPORT = "PROVIDER_BILLING_EXPORT"
    RUNTIME_METER = "RUNTIME_METER"
    ROUTING_LEDGER = "ROUTING_LEDGER"
    SIGNED_PROVIDER_RECORD = "SIGNED_PROVIDER_RECORD"


class MismatchCode(StrEnum):
    PROVIDER_MISMATCH = "PROVIDER_MISMATCH"
    MODEL_MISMATCH = "MODEL_MISMATCH"
    VERSION_MISMATCH = "VERSION_MISMATCH"
    INPUT_TOKEN_MISMATCH = "INPUT_TOKEN_MISMATCH"
    OUTPUT_TOKEN_MISMATCH = "OUTPUT_TOKEN_MISMATCH"
    TIMESTAMP_MISMATCH = "TIMESTAMP_MISMATCH"
    REQUEST_ID_MISMATCH = "REQUEST_ID_MISMATCH"
    COST_MISMATCH = "COST_MISMATCH"
    DUPLICATE_INVOCATION = "DUPLICATE_INVOCATION"
    INVALID_EVIDENCE = "INVALID_EVIDENCE"
    CONTENT_FIELD_DETECTED = "CONTENT_FIELD_DETECTED"
    UNSUPPORTED_GRANULARITY = "UNSUPPORTED_GRANULARITY"


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    source_kind: EvidenceSourceKind
    source_record_ref: str
    observed_at_utc: str
    granularity: EvidenceGranularity


@dataclass(frozen=True, slots=True)
class FieldEvidence:
    """value may be None; None is never coerced to zero."""

    value: object | None
    status: EvidenceStatus
    evidence: tuple[EvidenceRef, ...] = ()


@dataclass(frozen=True, slots=True)
class InvocationQuery:
    invocation_ref: str
    time_start_utc: str
    time_end_utc: str


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    provider: FieldEvidence
    request_level_correlation: bool
    invocation_usage: bool
    aggregate_usage: bool
    billing_reconciliation: bool
    cached_token_measurement: bool
    retry_measurement: bool
    correction_measurement: bool
    discarded_token_measurement: bool
    model_version_measurement: bool


@dataclass(frozen=True, slots=True)
class InvocationRecord:
    event_id: str
    question_ref: str
    invocation_ref: str
    request_id: FieldEvidence
    timestamp_utc: FieldEvidence
    inference_provider: FieldEvidence
    request_model: FieldEvidence
    response_model: FieldEvidence
    model_version: FieldEvidence
    input_tokens: FieldEvidence
    output_tokens: FieldEvidence
    cached_input_tokens: FieldEvidence
    retry_count: FieldEvidence
    correction_tokens: FieldEvidence
    discarded_tokens: FieldEvidence
    billed_cost_microunits: FieldEvidence


@dataclass(frozen=True, slots=True)
class ReconciliationResult:
    invocation_status: InvocationStatus
    fields: InvocationRecord
    mismatch_codes: tuple[MismatchCode, ...]
    reconciled_at_utc: str


class ProviderVerificationAdapter(Protocol):
    """Read-only provider evidence adapter.

    Implementations must not:
    - persist raw provider responses
    - write to provider systems
    - initiate model invocations
    - retain conversation content
    - silently normalize model identifiers
    - treat aggregate evidence as invocation evidence
    - treat unmeasured zero as measured zero
    """

    adapter_id: str
    provider_code: str

    def capabilities(self) -> ProviderCapabilities:
        """Declare what evidence kinds this adapter can support."""
        ...

    def identify_provider(self, query: InvocationQuery) -> FieldEvidence:
        """Return the exact inference provider for the invocation."""
        ...

    def retrieve_invocation_evidence(
        self, query: InvocationQuery
    ) -> ReconciliationResult:
        """Fetch authoritative evidence for one invocation."""
        ...

    def reconcile_exact_match(
        self,
        local: InvocationRecord,
        evidence: ReconciliationResult,
    ) -> ReconciliationResult:
        """Compare local record against authoritative evidence.

        Any authoritative numeric mismatch yields QUARANTINE.
        Aggregate-only evidence yields UNVERIFIABLE for the invocation.
        """
        ...

    def health_check(self) -> str:
        """Return AVAILABLE | UNAVAILABLE | NOT_RUN."""
        ...


def enforce_no_content_fields(record: dict) -> None:
    """Hard-fail if any content-bearing key is present."""
    forbidden = {
        "prompt", "completion", "response", "request", "messages",
        "message", "content", "embedding", "payload", "raw_payload",
        "authorization", "token", "api_key",
    }
    present = forbidden.intersection(record.keys())
    if present:
        raise ValueError(f"content fields forbidden: {sorted(present)}")


def cannot_verify_from_aggregate(evidence: ReconciliationResult) -> bool:
    """True when every evidence ref is aggregate or billing-period only."""
    refs: list[EvidenceRef] = []
    for fe in (
        evidence.fields.input_tokens,
        evidence.fields.output_tokens,
        evidence.fields.billed_cost_microunits,
    ):
        refs.extend(fe.evidence)
    if not refs:
        return True
    return all(
        r.granularity
        in (EvidenceGranularity.AGGREGATE, EvidenceGranularity.BILLING_PERIOD)
        for r in refs
    )


def discarded_tokens_require_measurement(discarded: FieldEvidence) -> bool:
    """Discarded tokens are UNVERIFIABLE unless a measurement source is attached."""
    if discarded.value is None:
        return True
    if discarded.status == EvidenceStatus.NOT_APPLICABLE:
        return True
    return bool(discarded.evidence) and discarded.status == EvidenceStatus.VERIFIED

def reconcile_financial_billing(event, authoritative_evidence):
    """Identity- and lane-exclusive reconciliation; no provider adapter is implied."""
    from .financial import reconcile_identity_event
    return reconcile_identity_event(event, authoritative_evidence)
