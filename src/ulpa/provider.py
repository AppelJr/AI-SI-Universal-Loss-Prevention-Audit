"""Read-only provider evidence contract; no concrete provider is connected."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class VerificationOutcome(StrEnum):
    VERIFIED = "VERIFIED"
    MISMATCH = "MISMATCH"
    UNVERIFIABLE = "UNVERIFIABLE"
    PENDING = "PENDING"


@dataclass(frozen=True, slots=True)
class InvocationEvidence:
    invocation_ref: str
    provider: str
    exact_model_id: str
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None
    cost_microunits: int | None
    currency: str | None
    evidence_ref: str


@dataclass(frozen=True, slots=True)
class VerificationResult:
    outcome: VerificationOutcome
    verified_fields: tuple[str, ...]
    discrepancies: tuple[str, ...]
    evidence_ref: str
    granularity: str = "INVOCATION"


class ProviderEvidenceAdapter(Protocol):
    """Adapter must authenticate provider origin and reconcile one invocation."""

    provider_id: str

    def verify_invocation(self, evidence: InvocationEvidence) -> VerificationResult:
        """Return VERIFIED only for independently authenticated, exact invocation evidence.

        Aggregate evidence cannot verify an individual invocation. Implementations
        must not accept or retain request/response content.
        """
        ...
