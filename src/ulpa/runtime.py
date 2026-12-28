"""Runtime-side invocation recorder for provider adapter call boundaries.

A serving adapter supplies metadata-only events. Raw prompts and responses are
never passed to the ledger. VERIFIED invocation evidence requires an independent
evidence verifier. Signed SCAR VERIFIED requires a separate cryptographic
attestation verifier; a signature-shaped value is not sufficient.
"""
from __future__ import annotations

import inspect
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import uuid4

from .attestation import (
    AttestationReceipt,
    AttestationVerifier,
    SignedSCARSink,
    attest_numeric_event,
)
from .contracts import AuditEvent, EvidenceStatus, InvocationStatus
from .ledger import HashChainLedger


class RuntimeAuditError(RuntimeError):
    """Base class for runtime audit failures."""


class RuntimeAuditWriteError(RuntimeAuditError):
    """The invocation could not be represented in the append-only ledger."""


class InvocationContext:
    __slots__ = ("invocation_ref", "question_ref", "provider", "model", "session_ref", "turn_ref", "turn_sequence")

    def __init__(self, *, question_ref: str, provider: str, model: str, session_ref: str | None = None, turn_ref: str | None = None, turn_sequence: int | None = None) -> None:
        if not isinstance(question_ref, str) or not question_ref:
            raise ValueError("question_ref is required")
        if not isinstance(provider, str) or not provider:
            raise ValueError("exact provider identifier is required")
        if not isinstance(model, str) or not model:
            raise ValueError("exact model identifier is required")
        self.invocation_ref = str(uuid4())
        self.question_ref = question_ref
        self.provider = provider
        self.model = model
        self.session_ref = session_ref
        self.turn_ref = turn_ref
        self.turn_sequence = turn_sequence
        if any(value is not None for value in (session_ref, turn_ref, turn_sequence)):
            if not session_ref or not turn_ref or isinstance(turn_sequence, bool) or not isinstance(turn_sequence, int) or turn_sequence < 1:
                raise ValueError("session_ref, turn_ref, and positive turn_sequence must be supplied together")


EventFactory = Callable[[InvocationContext, str, str, Any, BaseException | None], AuditEvent]
EvidenceVerifier = Callable[[AuditEvent], bool]


class ProviderInvocationRecorder:
    """Record metadata around actual synchronous or asynchronous provider calls.

    scar_sink is optional. If configured, scar_verifier must independently
    validate the exact GateOne event returned by append_event. Without it,
    SCAR attestation is BLOCKED rather than inferred from signature presence.
    """

    def __init__(
        self,
        ledger: HashChainLedger,
        scar_sink: SignedSCARSink | None = None,
        scar_verifier: AttestationVerifier | None = None,
    ) -> None:
        if not isinstance(ledger, HashChainLedger):
            raise TypeError("ledger must be a HashChainLedger")
        if scar_verifier is not None and not callable(scar_verifier):
            raise TypeError("scar_verifier must be callable")
        self._ledger = ledger
        self._scar_sink = scar_sink
        self._scar_verifier = scar_verifier
        self.last_attestation: AttestationReceipt | None = None

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def _append(
        self,
        context: InvocationContext,
        started: str,
        completed: str,
        result: Any,
        error: BaseException | None,
        event_factory: EventFactory,
        evidence_verifier: EvidenceVerifier | None,
    ) -> dict[str, Any]:
        try:
            event = event_factory(context, started, completed, result, error)
            if not isinstance(event, AuditEvent):
                raise TypeError("event_factory must return AuditEvent")
            if (
                event.invocation_ref != context.invocation_ref
                or event.question_ref != context.question_ref
                or event.provider != context.provider
                or event.model != context.model
            ):
                raise ValueError("event identity/provider/model mismatch")
            if error is not None and event.invocation_status == InvocationStatus.PASS:
                raise ValueError("failed provider call cannot be recorded as PASS")
            if context.session_ref is not None:
                if event.schema_version == "ulpa.event/1.1" and (
                    event.session_ref != context.session_ref
                    or event.turn_ref != context.turn_ref
                    or event.turn_sequence != context.turn_sequence
                ):
                    raise ValueError("event turn/session correlation mismatch")
                event = replace(
                    event,
                    session_ref=context.session_ref,
                    turn_ref=context.turn_ref,
                    turn_sequence=context.turn_sequence,
                    schema_version="ulpa.event/1.1",
                )
            if event.evidence_status == EvidenceStatus.VERIFIED:
                if evidence_verifier is None or evidence_verifier(event) is not True:
                    event = replace(
                        event,
                        evidence_status=EvidenceStatus.UNVERIFIABLE,
                        invocation_status=InvocationStatus.QUARANTINE,
                    )
            entry = self._ledger.append(event)
            self.last_attestation = attest_numeric_event(
                self._scar_sink, entry, self._scar_verifier
            )
            return entry
        except Exception as exc:
            raise RuntimeAuditWriteError("provider invocation audit append failed") from exc

    def invoke(
        self,
        *,
        question_ref: str,
        provider: str,
        model: str,
        call: Callable[[], Any],
        event_factory: EventFactory,
        evidence_verifier: EvidenceVerifier | None = None,
        session_ref: str | None = None,
        turn_ref: str | None = None,
        turn_sequence: int | None = None,
    ) -> Any:
        if not callable(call) or not callable(event_factory):
            raise TypeError("call and event_factory must be callable")
        context = InvocationContext(question_ref=question_ref, provider=provider, model=model, session_ref=session_ref, turn_ref=turn_ref, turn_sequence=turn_sequence)
        started, result, error = self._now(), None, None
        try:
            result = call()
            if inspect.isawaitable(result):
                if inspect.iscoroutine(result):
                    result.close()
                raise TypeError("awaitable supplied to invoke(); use invoke_async()")
        except BaseException as exc:
            error = exc
        self._append(context, started, self._now(), result, error, event_factory, evidence_verifier)
        if error is not None:
            raise error
        return result

    async def invoke_async(
        self,
        *,
        question_ref: str,
        provider: str,
        model: str,
        call: Callable[[], Any],
        event_factory: EventFactory,
        evidence_verifier: EvidenceVerifier | None = None,
        session_ref: str | None = None,
        turn_ref: str | None = None,
        turn_sequence: int | None = None,
    ) -> Any:
        if not callable(call) or not callable(event_factory):
            raise TypeError("call and event_factory must be callable")
        context = InvocationContext(question_ref=question_ref, provider=provider, model=model, session_ref=session_ref, turn_ref=turn_ref, turn_sequence=turn_sequence)
        started, result, error = self._now(), None, None
        try:
            pending = call()
            if not inspect.isawaitable(pending):
                raise TypeError("invoke_async() call must return an awaitable")
            result = await pending
        except BaseException as exc:
            error = exc
        self._append(context, started, self._now(), result, error, event_factory, evidence_verifier)
        if error is not None:
            raise error
        return result

class IdentityFinancialRecorder:
    """Append a financial event only to its identity-bound independent ledger."""
    def __init__(self, ledger) -> None:
        from .financial import IdentityFinancialLedger
        if not isinstance(ledger, IdentityFinancialLedger):
            raise TypeError("ledger must be an IdentityFinancialLedger")
        self._ledger = ledger

    def record(self, event):
        from .financial import FinancialEvent
        if not isinstance(event, FinancialEvent):
            raise TypeError("record requires FinancialEvent")
        if event.identity_id != self._ledger.identity_id:
            raise RuntimeAuditWriteError("financial event identity does not match bound ledger")
        try:
            return self._ledger.append(event)
        except Exception as exc:
            raise RuntimeAuditWriteError("identity financial append failed") from exc
