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


_ALLOWED = frozenset({
    "schema_version", "event_id", "observed_at", "invocation_ref", "question_ref",
    "provider", "model", "event_type", "invocation_status", "evidence_status",
    "input_tokens", "output_tokens", "cached_input_tokens", "discarded_tokens",
    "correction_tokens", "cost_microunits", "currency", "measurement_source", "evidence_ref",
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
    cost_microunits: int | None = None
    currency: str | None = None
    measurement_source: str | None = None
    evidence_ref: str | None = None
    schema_version: str = "ulpa.event/1.0"

    def __post_init__(self) -> None:
        try:
            UUID(self.event_id)
        except ValueError as exc:
            raise ValueError("event_id must be a UUID") from exc
        _opaque_ref(self.invocation_ref, "invocation_ref")
        _opaque_ref(self.question_ref, "question_ref")
        if not self.provider or len(self.provider) > 128:
            raise ValueError("provider must be a non-empty exact provider identifier")
        if not self.model or len(self.model) > 256:
            raise ValueError("model must be a non-empty exact model identifier")
        if self.schema_version != "ulpa.event/1.0":
            raise ValueError("unsupported schema_version")
        try:
            stamp = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
        except (ValueError, AttributeError) as exc:
            raise ValueError("observed_at must be ISO-8601") from exc
        if stamp.tzinfo is None:
            raise ValueError("observed_at must include timezone")
        for field in ("input_tokens", "output_tokens", "cached_input_tokens",
                      "discarded_tokens", "correction_tokens", "cost_microunits"):
            _count(getattr(self, field), field)
        if self.currency is not None and (
            len(self.currency) != 3 or not self.currency.isalpha() or self.currency.upper() != self.currency
        ):
            raise ValueError("currency must be a three-letter uppercase code or null")
        if self.cost_microunits is not None and self.currency is None:
            raise ValueError("cost requires explicit currency")
        if (self.discarded_tokens is not None or self.correction_tokens is not None) and not self.measurement_source:
            raise ValueError("discarded/correction counts require a measurement_source")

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
        return cls(**values)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version, "event_id": self.event_id,
            "observed_at": self.observed_at, "invocation_ref": self.invocation_ref,
            "question_ref": self.question_ref, "provider": self.provider, "model": self.model,
            "event_type": self.event_type, "invocation_status": self.invocation_status.value,
            "evidence_status": self.evidence_status.value, "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens, "cached_input_tokens": self.cached_input_tokens,
            "discarded_tokens": self.discarded_tokens, "correction_tokens": self.correction_tokens,
            "cost_microunits": self.cost_microunits, "currency": self.currency,
            "measurement_source": self.measurement_source, "evidence_ref": self.evidence_ref,
        }

    @staticmethod
    def now_utc() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
