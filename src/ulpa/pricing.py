"""Published list-price calculations, kept separate from billed-cost evidence."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlparse

from .contracts import AuditEvent
from .diamond import verify_invocation


_TOKENS_PER_MILLION = 1_000_000


def _nonnegative_integer(value: int, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")


def _timestamp(value: str, field: str) -> None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"{field} must be ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include timezone")


@dataclass(frozen=True, slots=True)
class RateCard:
    provider: str
    model: str
    input_microunits_per_million: int
    output_microunits_per_million: int
    currency: str
    source_url: str
    effective_at: str
    retrieved_at: str

    def __post_init__(self) -> None:
        if not self.provider or not self.model:
            raise ValueError("provider and exact model identifier are required")
        for field in ("input_microunits_per_million", "output_microunits_per_million"):
            _nonnegative_integer(getattr(self, field), field)
        if len(self.currency) != 3 or not self.currency.isalpha() or self.currency.upper() != self.currency:
            raise ValueError("currency must be a three-letter uppercase code")
        parsed_url = urlparse(self.source_url)
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise ValueError("source_url must be an HTTPS source document")
        _timestamp(self.effective_at, "effective_at")
        _timestamp(self.retrieved_at, "retrieved_at")

    def calculate(self, event: AuditEvent) -> "ListPriceEstimate":
        if event.provider != self.provider or event.model != self.model:
            raise ValueError("rate card provider/model must exactly match the audit event")
        if not verify_invocation(event).accepted:
            raise ValueError("list-price estimates require verified invocation-level evidence")

        input_cost = (
            _round_per_million(event.input_tokens, self.input_microunits_per_million)
            if event.input_tokens is not None else None
        )
        output_cost = (
            _round_per_million(event.output_tokens, self.output_microunits_per_million)
            if event.output_tokens is not None else None
        )
        total = input_cost + output_cost if input_cost is not None and output_cost is not None else None
        return ListPriceEstimate(
            provider=self.provider,
            model=self.model,
            currency=self.currency,
            input_microunits_per_million=self.input_microunits_per_million,
            output_microunits_per_million=self.output_microunits_per_million,
            input_microunits=input_cost,
            output_microunits=output_cost,
            total_microunits=total,
            complete=total is not None,
            source_url=self.source_url,
            effective_at=self.effective_at,
            retrieved_at=self.retrieved_at,
            basis="PUBLISHED_LIST_PRICE_ESTIMATE",
        )


@dataclass(frozen=True, slots=True)
class ListPriceEstimate:
    provider: str
    model: str
    currency: str
    input_microunits_per_million: int
    output_microunits_per_million: int
    input_microunits: int | None
    output_microunits: int | None
    total_microunits: int | None
    complete: bool
    source_url: str
    effective_at: str
    retrieved_at: str
    basis: str


def _round_per_million(token_count: int, rate: int) -> int:
    numerator = token_count * rate
    return (numerator + _TOKENS_PER_MILLION // 2) // _TOKENS_PER_MILLION

# Counterfactual arithmetic is separate from RateCard list-price estimates.
from .financial import calculate_projected_savings, counterfactual_savings
