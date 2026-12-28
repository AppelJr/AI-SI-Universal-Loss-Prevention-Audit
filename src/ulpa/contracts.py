"""Strict allowlist contract. Content-bearing and unknown fields are rejected."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import UUID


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


class EvidenceGranularity(StrEnum):
    INVOCATION = "INVOCATION"
    AGGREGATE = "AGGREGATE"
    BILLING_PERIOD = "BILLING_PERIOD"


class BillingEvidenceKind(StrEnum):
    PROVIDER_BILLING_EXPORT = "PROVIDER_BILLING_EXPORT"
    SIGNED_PROVIDER_RECORD = "SIGNED_PROVIDER_RECORD"


_ALLOWED = frozenset({
    "schema_version", "event_id", "observed_at", "invocation_ref", "question_ref",
    "provider", "model", "event_type", "invocation_status", "evidence_status",
    "input_tokens", "output_tokens", "cached_input_tokens", "discarded_tokens",
    "correction_tokens", "reply_count", "retry_count", "cost_microunits", "currency",
    "measurement_source", "evidence_ref", "evidence_granularity",
    "billing_evidence_kind", "billing_evidence_ref", "session_ref", "turn_ref",
    "turn_sequence", "billing_status", "sequence",
})
_SENSITIVE = frozenset({
    "prompt", "completion", "response", "request", "messages", "message", "content",
    "embedding", "payload", "raw_payload", "authorization", "api_key", "token",
    "secret", "email", "name", "user_id",
})


def _opaque_ref(value: str, field: str) -> None:
    if not isinstance(value, str) or not value or len(value) > 128 or any(c.isspace() for c in value):
        raise ValueError(f"{field} must be a non-empty opaque reference <=128 chars")
    try:
        UUID(value)
    except ValueError:
        if len(value) < 24:
            raise ValueError(f"{field} must be a UUID or >=24-character opaque reference")


def _count(value: Any, field: str) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise ValueError(f"{field} must be a non-negative integer or null")


@dataclass(frozen=True, slots=True)
class AuditEvent:
    event_id: str
    observed_at: str
    invocation_ref: str
    question_ref: str
    provider: str
    model: str
    event_type: str
    invocation_status: InvocationStatus
    evidence_status: EvidenceStatus
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    discarded_tokens: int | None = None
    correction_tokens: int | None = None
    reply_count: int | None = None
    retry_count: int | None = None
    cost_microunits: int | None = None
    currency: str | None = None
    measurement_source: str | None = None
    evidence_ref: str | None = None
    evidence_granularity: EvidenceGranularity | None = None
    billing_evidence_kind: BillingEvidenceKind | None = None
    billing_evidence_ref: str | None = None
    session_ref: str | None = None
    turn_ref: str | None = None
    turn_sequence: int | None = None
    billing_status: str = "UNVERIFIABLE"
    sequence: int | None = None
    schema_version: str = "ulpa.event/1.0"

    def __post_init__(self) -> None:
        try:
            UUID(self.event_id)
        except ValueError as exc:
            raise ValueError("event_id must be a UUID") from exc
        _opaque_ref(self.invocation_ref, "invocation_ref")
        _opaque_ref(self.question_ref, "question_ref")
        if not isinstance(self.provider, str) or not self.provider or len(self.provider) > 128:
            raise ValueError("provider must be a non-empty exact provider identifier")
        if not isinstance(self.model, str) or not self.model or len(self.model) > 256:
            raise ValueError("model must be a non-empty exact model identifier")
        if not isinstance(self.event_type, str) or not self.event_type or len(self.event_type) > 128:
            raise ValueError("event_type must be a non-empty event identifier")
        if self.schema_version not in {"ulpa.event/1.0", "ulpa.event/1.1"}:
            raise ValueError("unsupported schema_version")
        if self.schema_version == "ulpa.event/1.1":
            if self.session_ref is None or self.turn_ref is None or self.turn_sequence is None:
                raise ValueError("ulpa.event/1.1 requires session_ref, turn_ref, and turn_sequence")
            _opaque_ref(self.session_ref, "session_ref")
            _opaque_ref(self.turn_ref, "turn_ref")
            _count(self.turn_sequence, "turn_sequence")
        if self.billing_status not in {"VERIFIED", "PENDING", "UNVERIFIABLE", "NOT_APPLICABLE"}:
            raise ValueError("billing_status must be VERIFIED, PENDING, UNVERIFIABLE, or NOT_APPLICABLE")
        if self.billing_status == "VERIFIED" and self.cost_microunits is None:
            raise ValueError("VERIFIED billing requires a measured cost")
        if not isinstance(self.invocation_status, InvocationStatus):
            raise ValueError("invocation_status must be a supported status")
        if not isinstance(self.evidence_status, EvidenceStatus):
            raise ValueError("evidence_status must be a supported status")
        if self.evidence_granularity is not None and not isinstance(
            self.evidence_granularity, EvidenceGranularity
        ):
            raise ValueError("evidence_granularity must be a supported granularity")
        if self.billing_evidence_kind is not None and not isinstance(
            self.billing_evidence_kind, BillingEvidenceKind
        ):
            raise ValueError("billing_evidence_kind must be a supported billing source")
        try:
            stamp = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
        except (ValueError, AttributeError) as exc:
            raise ValueError("observed_at must be ISO-8601") from exc
        if stamp.tzinfo is None:
            raise ValueError("observed_at must include timezone")
        for field in ("input_tokens", "output_tokens", "cached_input_tokens",
                      "discarded_tokens", "correction_tokens", "reply_count",
                      "retry_count", "cost_microunits", "turn_sequence", "sequence"):
            _count(getattr(self, field), field)
        if self.measurement_source is not None and (
            not isinstance(self.measurement_source, str)
            or not self.measurement_source
            or len(self.measurement_source) > 256
        ):
            raise ValueError("measurement_source must be a non-empty identifier <=256 chars")
        if self.evidence_ref is not None and (
            not isinstance(self.evidence_ref, str)
            or not self.evidence_ref
            or len(self.evidence_ref) > 512
        ):
            raise ValueError("evidence_ref must be a non-empty reference <=512 chars")
        if self.currency is not None and (
            len(self.currency) != 3 or not self.currency.isalpha() or self.currency.upper() != self.currency
        ):
            raise ValueError("currency must be a three-letter uppercase code or null")
        if self.cost_microunits is not None and self.currency is None:
            raise ValueError("cost requires explicit currency")
        if self.cost_microunits is not None and (
            self.billing_evidence_kind is None or not self.billing_evidence_ref
        ):
            raise ValueError("billed cost requires billing evidence kind and reference")
        if self.cost_microunits is None and (
            self.billing_evidence_kind is not None or self.billing_evidence_ref is not None
        ):
            raise ValueError("billing evidence cannot be attached without a billed cost")
        if self.billing_evidence_ref is not None and (
            not isinstance(self.billing_evidence_ref, str)
            or not self.billing_evidence_ref
            or len(self.billing_evidence_ref) > 512
        ):
            raise ValueError("billing_evidence_ref must be a non-empty reference <=512 chars")
        measured_fields = (
            self.input_tokens, self.output_tokens, self.cached_input_tokens,
            self.discarded_tokens, self.correction_tokens, self.reply_count,
            self.retry_count, self.cost_microunits,
        )
        if any(value is not None for value in measured_fields):
            if not self.measurement_source or not self.evidence_ref:
                raise ValueError("measured values require measurement_source and evidence_ref")
        if self.evidence_status == EvidenceStatus.VERIFIED and (
            self.evidence_granularity != EvidenceGranularity.INVOCATION
        ):
            raise ValueError("verified invocation events require INVOCATION evidence_granularity")
        if self.evidence_status == EvidenceStatus.VERIFIED and (
            not self.measurement_source or not self.evidence_ref
        ):
            raise ValueError("verified events require measurement_source and evidence_ref")

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> "AuditEvent":
        if not isinstance(data, dict):
            raise TypeError("event must be an object")
        unknown = set(data) - _ALLOWED
        if unknown:
            sensitive = sorted(unknown & _SENSITIVE)
            if sensitive:
                raise ValueError(f"content-bearing or sensitive fields forbidden: {sensitive}")
            raise ValueError(f"unknown event fields forbidden: {sorted(unknown)}")
        required = {"event_id", "observed_at", "invocation_ref", "question_ref",
                    "provider", "model", "event_type", "invocation_status", "evidence_status"}
        missing = required - set(data)
        if missing:
            raise ValueError(f"missing required fields: {sorted(missing)}")
        values = dict(data)
        values["invocation_status"] = InvocationStatus(values["invocation_status"])
        values["evidence_status"] = EvidenceStatus(values["evidence_status"])
        if values.get("evidence_granularity") is not None:
            values["evidence_granularity"] = EvidenceGranularity(values["evidence_granularity"])
        if values.get("billing_evidence_kind") is not None:
            values["billing_evidence_kind"] = BillingEvidenceKind(values["billing_evidence_kind"])
        return cls(**values)

    def to_mapping(self) -> dict[str, Any]:
        mapping = {
            "schema_version": self.schema_version, "event_id": self.event_id,
            "observed_at": self.observed_at, "invocation_ref": self.invocation_ref,
            "question_ref": self.question_ref, "provider": self.provider, "model": self.model,
            "event_type": self.event_type, "invocation_status": self.invocation_status.value,
            "evidence_status": self.evidence_status.value, "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens, "cached_input_tokens": self.cached_input_tokens,
            "discarded_tokens": self.discarded_tokens, "correction_tokens": self.correction_tokens,
            "reply_count": self.reply_count, "retry_count": self.retry_count,
            "cost_microunits": self.cost_microunits, "currency": self.currency,
            "measurement_source": self.measurement_source, "evidence_ref": self.evidence_ref,
            "evidence_granularity": (
                self.evidence_granularity.value if self.evidence_granularity is not None else None
            ),
            "billing_evidence_kind": (
                self.billing_evidence_kind.value if self.billing_evidence_kind is not None else None
            ),
            "billing_evidence_ref": self.billing_evidence_ref,
            "session_ref": self.session_ref, "turn_ref": self.turn_ref,
            "turn_sequence": self.turn_sequence, "billing_status": self.billing_status,
        }
        if self.sequence is not None:
            mapping["sequence"] = self.sequence
        return mapping

    @staticmethod
    def now_utc() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

# ULPA-FIN-001 is additive. ulpa.event/1.1 adds turn/session correlation and explicit billing status while retaining 1.0 compatibility.
from .financial import (
    BillingEvidence, EvidenceClass, EvidenceSource, FinancialContractError,
    FinancialEvent, FinancialLane, FinancialMeasure, SavingsAssessment,
    VerificationStatus, calculate_projected_savings, counterfactual_savings,
    reconcile_identity_event, validate_model_temperature, validate_temperature,
)
