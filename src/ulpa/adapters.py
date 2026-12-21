"""Provider-specific metadata adapters at actual SDK call boundaries.

These wrappers do not initiate requests, retain content, or infer billing.
The caller supplies the exact provider SDK call closure, exact model identifier,
opaque question_ref, and a configured ProviderInvocationRecorder.
Provider response usage is recorded as PENDING evidence; only an independent
provider-evidence verifier may upgrade an event to VERIFIED.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

from .contracts import (
    AuditEvent,
    EvidenceGranularity,
    EvidenceStatus,
    InvocationStatus,
)
from .ledger import HashChainLedger
from .runtime import ProviderInvocationRecorder


def _field(value: Any, *names: str) -> Any:
    """Read only named metadata fields from a provider response object."""
    for name in names:
        if isinstance(value, dict):
            if name in value:
                return value[name]
        else:
            candidate = getattr(value, name, None)
            if candidate is not None:
                return candidate
    return None


def _integer(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _usage_for(provider: str, result: Any) -> tuple[int | None, int | None, int | None, str | None]:
    usage = _field(result, "usage")
    if usage is None:
        return None, None, None, None

    if provider == "openai":
        input_tokens = _integer(_field(usage, "input_tokens", "prompt_tokens"))
        output_tokens = _integer(_field(usage, "output_tokens", "completion_tokens"))
        details = _field(usage, "input_tokens_details", "prompt_tokens_details")
        cached = _integer(_field(details, "cached_tokens")) if details is not None else None
    elif provider == "anthropic":
        input_tokens = _integer(_field(usage, "input_tokens"))
        output_tokens = _integer(_field(usage, "output_tokens"))
        cached = _integer(_field(usage, "cache_read_input_tokens"))
    elif provider == "xai":
        input_tokens = _integer(_field(usage, "input_tokens", "prompt_tokens"))
        output_tokens = _integer(_field(usage, "output_tokens", "completion_tokens"))
        cached = None
    else:
        raise ValueError("provider must be one of: openai, anthropic, xai")

    request_ref = _field(result, "_request_id", "request_id", "id")
    if not isinstance(request_ref, str) or not request_ref.strip() or len(request_ref) > 512:
        # Without a provider response identifier, usage values are not persisted
        # as invocation-level measurements.
        return None, None, None, None
    if input_tokens is None and output_tokens is None and cached is None:
        return None, None, None, None
    return input_tokens, output_tokens, cached, request_ref


def invoke_provider(
    *,
    recorder: ProviderInvocationRecorder,
    provider: str,
    model: str,
    question_ref: str,
    call: Callable[[], Any],
) -> Any:
    """Execute exactly one supplied provider call and account for its metadata."""
    provider_code = provider
    if provider_code not in {"openai", "anthropic", "xai"}:
        raise ValueError("provider must be one of: openai, anthropic, xai")
    if not isinstance(recorder, ProviderInvocationRecorder):
        raise TypeError("recorder must be a ProviderInvocationRecorder")
    if not isinstance(model, str) or not model or model != model.strip():
        raise ValueError("exact provider model identifier is required")

    def event_factory(context, started, completed, result, error) -> AuditEvent:
        input_tokens, output_tokens, cached_tokens, provider_ref = (
            _usage_for(provider_code, result) if error is None else (None, None, None, None)
        )
        measured = provider_ref is not None
        return AuditEvent(
            event_id=str(uuid4()),
            observed_at=completed,
            invocation_ref=context.invocation_ref,
            question_ref=context.question_ref,
            provider=context.provider,
            model=context.model,
            event_type="PROVIDER_INVOCATION",
            invocation_status=InvocationStatus.FAIL if error is not None else InvocationStatus.PASS,
            evidence_status=EvidenceStatus.PENDING if measured else EvidenceStatus.UNVERIFIABLE,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_tokens,
            measurement_source="provider_response_usage" if measured else None,
            evidence_ref=provider_ref,
            evidence_granularity=EvidenceGranularity.INVOCATION if measured else None,
        )

    if provider_code == "openai":
        return recorder.invoke(
            question_ref=question_ref, provider="openai", model=model,
            call=call, event_factory=event_factory,
        )
    if provider_code == "anthropic":
        return recorder.invoke(
            question_ref=question_ref, provider="anthropic", model=model,
            call=call, event_factory=event_factory,
        )
    return recorder.invoke(
        question_ref=question_ref, provider="xai", model=model,
        call=call, event_factory=event_factory,
    )


async def invoke_provider_async(
    *,
    recorder: ProviderInvocationRecorder,
    provider: str,
    model: str,
    question_ref: str,
    call: Callable[[], Any],
) -> Any:
    """Asynchronous counterpart; records the provider result before returning."""
    provider_code = provider.strip().lower()
    if provider_code not in {"openai", "anthropic", "xai"}:
        raise ValueError("provider must be one of: openai, anthropic, xai")
    if not isinstance(recorder, ProviderInvocationRecorder):
        raise TypeError("recorder must be a ProviderInvocationRecorder")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("exact provider model identifier is required")

    def event_factory(context, started, completed, result, error) -> AuditEvent:
        input_tokens, output_tokens, cached_tokens, provider_ref = (
            _usage_for(provider_code, result) if error is None else (None, None, None, None)
        )
        measured = provider_ref is not None
        return AuditEvent(
            event_id=str(uuid4()),
            observed_at=completed,
            invocation_ref=context.invocation_ref,
            question_ref=context.question_ref,
            provider=context.provider,
            model=context.model,
            event_type="PROVIDER_INVOCATION",
            invocation_status=InvocationStatus.FAIL if error is not None else InvocationStatus.PASS,
            evidence_status=EvidenceStatus.PENDING if measured else EvidenceStatus.UNVERIFIABLE,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_tokens,
            measurement_source="provider_response_usage" if measured else None,
            evidence_ref=provider_ref,
            evidence_granularity=EvidenceGranularity.INVOCATION if measured else None,
        )

    return await recorder.invoke_async(
        question_ref=question_ref,
        provider=provider_code,
        model=model,
        call=call,
        event_factory=event_factory,
    )
