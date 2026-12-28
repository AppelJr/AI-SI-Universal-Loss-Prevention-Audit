"""ULPA-FIN-001 identity-isolated financial measurement primitives.

This module is the single source of truth for financial lanes, evidence classes,
identity-bound event records, counterfactual arithmetic, and reconciliation.
It never treats estimates as billed expenditure or combines accounting lanes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading

from blake3 import blake3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable, Mapping

LEGACY_GENESIS = "0" * 64
LEGACY_SHA256_PROFILE = "ULPA-FINANCIAL-LEGACY-SHA256-UNVERSIONED-V0"
LEGACY_BLAKE3_PROFILE = "ULPA-FINANCIAL-LEGACY-BLAKE3-UNVERSIONED-V0"
BLAKE3_PROFILE = "ULPA-FINANCIAL-BLAKE3-256-V1"
GENESIS = blake3(b"ULPA-FINANCIAL-LEDGER-GENESIS/2").hexdigest()
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
MAX_MODEL_TEMPERATURE = Decimal("0.3")
IDENTITY_RE = re.compile(r"^[A-Za-z0-9_-]{24,128}$")


class FinancialLane(StrEnum):
    SUBSCRIPTION = "SUBSCRIPTION_ECONOMICS"
    API_TOKEN = "API_TOKEN_EXPENDITURE"
    INTERNAL_SERVING = "INTERNAL_SERVING_COST"


class EvidenceClass(StrEnum):
    AUTHORITATIVE_BILLING = "AUTHORITATIVE_BILLING"
    AUTHORITATIVE_SUBSCRIPTION = "AUTHORITATIVE_SUBSCRIPTION"
    AUTHORITATIVE_INTERNAL_COST = "AUTHORITATIVE_INTERNAL_COST"
    PUBLISHED_LIST_PRICE = "PUBLISHED_LIST_PRICE_ESTIMATE"
    COUNTERFACTUAL_MODEL = "COUNTERFACTUAL_MODEL"


class VerificationStatus(StrEnum):
    NOT_RUN = "NOT_RUN"
    BLOCKED = "BLOCKED"
    PENDING = "PENDING"
    RECONCILED = "RECONCILED"
    INDEPENDENTLY_VERIFIED = "INDEPENDENTLY_VERIFIED"
    UNVERIFIABLE = "UNVERIFIABLE"


class EvidenceSource(StrEnum):
    PROVIDER_BILLING_EXPORT = "PROVIDER_BILLING_EXPORT"
    SIGNED_PROVIDER_RECORD = "SIGNED_PROVIDER_RECORD"
    SUBSCRIPTION_INVOICE = "SUBSCRIPTION_INVOICE"
    INTERNAL_COST_LEDGER = "INTERNAL_COST_LEDGER"


class FinancialContractError(ValueError):
    pass


def _financial_profile(entry: Mapping[str, Any]) -> str:
    if "hash_profile" not in entry and "hash_algorithm" not in entry:
        return LEGACY_SHA256_PROFILE
    if entry.get("hash_algorithm") == "blake3" and "hash_profile" not in entry:
        return LEGACY_BLAKE3_PROFILE
    if entry.get("hash_algorithm") == "blake3" and entry.get("hash_profile") == BLAKE3_PROFILE:
        return BLAKE3_PROFILE
    raise FinancialContractError("non-BLAKE3 or unknown financial-ledger hash profile rejected")


def _financial_entry_hash(body: dict[str, Any], profile: str) -> str:
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    if profile in {BLAKE3_PROFILE, LEGACY_BLAKE3_PROFILE}:
        return blake3(encoded).hexdigest()
    if profile == LEGACY_SHA256_PROFILE:
        return hashlib.sha256(encoded).hexdigest()
    raise FinancialContractError(f"unsupported financial-ledger hash profile: {profile}")


def _identity(value: str) -> str:
    if not isinstance(value, str) or not IDENTITY_RE.fullmatch(value):
        raise FinancialContractError("identity_id must be an opaque 24-128 character reference")
    return value


def _decimal(value: Decimal | str | int, field: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise FinancialContractError(f"{field} must use Decimal/string/integer; binary floats are forbidden")
    try:
        result = value if isinstance(value, Decimal) else Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise FinancialContractError(f"{field} must be a finite decimal") from exc
    if not result.is_finite():
        raise FinancialContractError(f"{field} must be finite")
    return result


def _timestamp(value: str, field: str) -> None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError) as exc:
        raise FinancialContractError(f"{field} must be ISO-8601") from exc
    if parsed.tzinfo is None:
        raise FinancialContractError(f"{field} must include timezone")


@dataclass(frozen=True, slots=True)
class FinancialMeasure:
    value: Decimal
    unit: str
    evidence_class: EvidenceClass
    verification_status: VerificationStatus

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _decimal(self.value, "value"))
        if not isinstance(self.unit, str) or not self.unit.strip():
            raise FinancialContractError("every numeric output requires an explicit unit")
        if not isinstance(self.evidence_class, EvidenceClass):
            raise FinancialContractError("every numeric output requires an evidence class")
        if not isinstance(self.verification_status, VerificationStatus):
            raise FinancialContractError("every numeric output requires a verification status")


@dataclass(frozen=True, slots=True)
class BillingEvidence:
    identity_id: str
    lane: FinancialLane
    source: EvidenceSource
    evidence_ref: str
    currency: str
    amount_minor_units: int
    observed_at: str
    invocation_refs: tuple[str, ...] = ()
    verification_status: VerificationStatus = VerificationStatus.NOT_RUN
    verifier_ref: str | None = None

    def __post_init__(self) -> None:
        _identity(self.identity_id)
        if not isinstance(self.lane, FinancialLane):
            raise FinancialContractError("billing evidence lane is required")
        if not isinstance(self.source, EvidenceSource):
            raise FinancialContractError("authoritative evidence source is required")
        if not isinstance(self.evidence_ref, str) or not self.evidence_ref.strip():
            raise FinancialContractError("evidence_ref is required")
        if len(self.currency) != 3 or not self.currency.isalpha() or self.currency.upper() != self.currency:
            raise FinancialContractError("currency must be a three-letter uppercase code")
        if isinstance(self.amount_minor_units, bool) or not isinstance(self.amount_minor_units, int) or self.amount_minor_units < 0:
            raise FinancialContractError("amount_minor_units must be a non-negative integer")
        _timestamp(self.observed_at, "observed_at")
        if len(set(self.invocation_refs)) != len(self.invocation_refs):
            raise FinancialContractError("duplicate invocation references are forbidden")
        if not isinstance(self.verification_status, VerificationStatus):
            raise FinancialContractError("billing evidence verification status is required")
        if self.verifier_ref is not None and not self.verifier_ref.strip():
            raise FinancialContractError("verifier_ref must be non-empty when supplied")


@dataclass(frozen=True, slots=True)
class FinancialEvent:
    event_id: str
    identity_id: str
    observed_at: str
    lane: FinancialLane
    event_type: str
    amount_minor_units: int | None
    currency: str | None
    evidence_class: EvidenceClass
    verification_status: VerificationStatus
    evidence_ref: str | None = None
    invocation_ref: str | None = None
    provider: str | None = None
    model: str | None = None
    billing_evidence_ref: str | None = None
    domain: str = "general"
    unit: str = "minor_currency_unit"
    schema_version: str = "ulpa.financial/1.0"

    def __post_init__(self) -> None:
        if not isinstance(self.event_id, str) or not self.event_id.strip():
            raise FinancialContractError("event_id is required")
        _identity(self.identity_id)
        _timestamp(self.observed_at, "observed_at")
        if not isinstance(self.lane, FinancialLane):
            raise FinancialContractError("one accounting lane is required")
        if not isinstance(self.evidence_class, EvidenceClass):
            raise FinancialContractError("evidence_class is required")
        if not isinstance(self.verification_status, VerificationStatus):
            raise FinancialContractError("verification_status is required")
        if self.schema_version != "ulpa.financial/1.0":
            raise FinancialContractError("unsupported financial schema version")
        if self.amount_minor_units is not None and (
            isinstance(self.amount_minor_units, bool)
            or not isinstance(self.amount_minor_units, int)
            or self.amount_minor_units < 0
        ):
            raise FinancialContractError("amount_minor_units must be a non-negative integer or null")
        if self.amount_minor_units is not None and (
            not self.currency or len(self.currency) != 3 or not self.currency.isalpha() or self.currency.upper() != self.currency
        ):
            raise FinancialContractError("numeric monetary values require an ISO currency unit")
        if self.amount_minor_units is None and self.currency is not None:
            raise FinancialContractError("currency without a measured amount is forbidden")
        if not self.unit or not self.domain:
            raise FinancialContractError("unit and domain are mandatory")
        if self.amount_minor_units is not None and self.unit != f"{self.currency} minor currency units":
            raise FinancialContractError("monetary unit must exactly match currency and minor-unit scale")
        if self.evidence_ref is not None and not self.evidence_ref.strip():
            raise FinancialContractError("evidence_ref must be non-empty when supplied")
        if self.billing_evidence_ref is not None and not self.billing_evidence_ref.strip():
            raise FinancialContractError("billing_evidence_ref must be non-empty when supplied")
        if self.amount_minor_units is not None and self.evidence_class in (
            EvidenceClass.AUTHORITATIVE_BILLING,
            EvidenceClass.AUTHORITATIVE_SUBSCRIPTION,
            EvidenceClass.AUTHORITATIVE_INTERNAL_COST,
        ) and not self.billing_evidence_ref:
            raise FinancialContractError("authoritative monetary event requires billing_evidence_ref")
        if self.verification_status in (VerificationStatus.RECONCILED, VerificationStatus.INDEPENDENTLY_VERIFIED) and not self.evidence_ref:
            raise FinancialContractError("reconciled/verified event requires evidence_ref")
        if self.lane == FinancialLane.API_TOKEN and self.evidence_class not in (
            EvidenceClass.AUTHORITATIVE_BILLING, EvidenceClass.PUBLISHED_LIST_PRICE,
        ):
            raise FinancialContractError("API expenditure requires billing or explicitly estimated list-price evidence")
        if self.lane == FinancialLane.SUBSCRIPTION and self.evidence_class not in (
            EvidenceClass.AUTHORITATIVE_SUBSCRIPTION, EvidenceClass.COUNTERFACTUAL_MODEL,
        ):
            raise FinancialContractError("subscription economics requires subscription evidence")
        if self.lane == FinancialLane.INTERNAL_SERVING and self.evidence_class not in (
            EvidenceClass.AUTHORITATIVE_INTERNAL_COST, EvidenceClass.COUNTERFACTUAL_MODEL,
        ):
            raise FinancialContractError("internal serving costs require internal-cost evidence")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version, "event_id": self.event_id,
            "identity_id": self.identity_id, "observed_at": self.observed_at,
            "lane": self.lane.value, "event_type": self.event_type,
            "amount_minor_units": self.amount_minor_units, "currency": self.currency,
            "evidence_class": self.evidence_class.value,
            "verification_status": self.verification_status.value,
            "evidence_ref": self.evidence_ref, "invocation_ref": self.invocation_ref,
            "provider": self.provider, "model": self.model,
            "billing_evidence_ref": self.billing_evidence_ref,
            "domain": self.domain, "unit": self.unit,
        }

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "FinancialEvent":
        allowed = {
            "schema_version", "event_id", "identity_id", "observed_at", "lane",
            "event_type", "amount_minor_units", "currency", "evidence_class",
            "verification_status", "evidence_ref", "invocation_ref", "provider",
            "model", "billing_evidence_ref", "domain", "unit",
        }
        if not isinstance(data, Mapping) or set(data) - allowed:
            raise FinancialContractError("unknown or content-bearing financial event fields rejected")
        values = dict(data)
        values["lane"] = FinancialLane(values["lane"])
        values["evidence_class"] = EvidenceClass(values["evidence_class"])
        values["verification_status"] = VerificationStatus(values["verification_status"])
        return cls(**values)


def _lane_source(lane: FinancialLane, source: EvidenceSource) -> bool:
    return {
        FinancialLane.API_TOKEN: source in (EvidenceSource.PROVIDER_BILLING_EXPORT, EvidenceSource.SIGNED_PROVIDER_RECORD),
        FinancialLane.SUBSCRIPTION: source == EvidenceSource.SUBSCRIPTION_INVOICE,
        FinancialLane.INTERNAL_SERVING: source == EvidenceSource.INTERNAL_COST_LEDGER,
    }[lane]


def reconcile_identity_event(
    event: FinancialEvent, evidence: BillingEvidence, *, evidence_verifier: Any = None
) -> FinancialMeasure:
    if event.identity_id != evidence.identity_id:
        raise FinancialContractError("cross-identity billing evidence rejected")
    if event.lane != evidence.lane:
        raise FinancialContractError("cross-lane reconciliation rejected")
    if not _lane_source(event.lane, evidence.source):
        raise FinancialContractError("evidence source is not authoritative for this accounting lane")
    if event.currency != evidence.currency or event.amount_minor_units != evidence.amount_minor_units:
        raise FinancialContractError("authoritative billing mismatch; quarantine required")
    if event.billing_evidence_ref != evidence.evidence_ref:
        raise FinancialContractError("billing evidence reference mismatch")
    if evidence.verification_status != VerificationStatus.INDEPENDENTLY_VERIFIED or not evidence.verifier_ref:
        raise FinancialContractError("authoritative billing evidence remains BLOCKED until independently verified")
    if evidence_verifier is None or not callable(evidence_verifier) or evidence_verifier(evidence) is not True:
        raise FinancialContractError("billing evidence verifier unavailable or failed: BLOCKED")
    if event.invocation_ref and event.invocation_ref not in evidence.invocation_refs:
        raise FinancialContractError("billing evidence does not bind this invocation")
    lane_evidence = {
        FinancialLane.API_TOKEN: EvidenceClass.AUTHORITATIVE_BILLING,
        FinancialLane.SUBSCRIPTION: EvidenceClass.AUTHORITATIVE_SUBSCRIPTION,
        FinancialLane.INTERNAL_SERVING: EvidenceClass.AUTHORITATIVE_INTERNAL_COST,
    }[event.lane]
    return FinancialMeasure(
        Decimal(evidence.amount_minor_units), f"{evidence.currency} minor currency units",
        lane_evidence, VerificationStatus.RECONCILED,
    )


@dataclass(frozen=True, slots=True)
class SavingsAssessment:
    identity_id: str
    lane: FinancialLane
    currency: str
    baseline: FinancialMeasure
    intervention: FinancialMeasure
    projected_savings: FinancialMeasure
    estimated_savings: FinancialMeasure
    reconciled_savings: FinancialMeasure
    independently_verified_savings: FinancialMeasure
    scope_ref: str
    quality_equivalence_ref: str

    def __post_init__(self) -> None:
        _identity(self.identity_id)
        if not isinstance(self.lane, FinancialLane):
            raise FinancialContractError("savings assessment must name exactly one lane")
        if not self.scope_ref or not self.quality_equivalence_ref:
            raise FinancialContractError("counterfactual scope and quality-equivalence evidence are required")
        measures = (self.baseline, self.intervention, self.projected_savings,
                    self.estimated_savings, self.reconciled_savings,
                    self.independently_verified_savings)
        if any(m.unit != f"{self.currency} minor currency units" for m in measures):
            raise FinancialContractError("counterfactual measures must use one explicit currency unit")
        if self.projected_savings.evidence_class != EvidenceClass.COUNTERFACTUAL_MODEL:
            raise FinancialContractError("projected savings must remain counterfactual")
        if self.estimated_savings.evidence_class not in (EvidenceClass.COUNTERFACTUAL_MODEL, EvidenceClass.PUBLISHED_LIST_PRICE):
            raise FinancialContractError("estimated savings evidence class invalid")
        if self.reconciled_savings.verification_status != VerificationStatus.RECONCILED:
            raise FinancialContractError("reconciled savings requires RECONCILED status")
        if self.independently_verified_savings.verification_status != VerificationStatus.INDEPENDENTLY_VERIFIED:
            raise FinancialContractError("independent savings requires independent verification status")


def calculate_projected_savings(
    baseline_event: FinancialEvent, intervention_event: FinancialEvent
) -> FinancialMeasure:
    """Pure arithmetic only; explicitly projected, never billed or verified."""
    if baseline_event.identity_id != intervention_event.identity_id:
        raise FinancialContractError("cross-identity counterfactual rejected")
    if baseline_event.lane != intervention_event.lane:
        raise FinancialContractError("cross-lane counterfactual rejected")
    if baseline_event.amount_minor_units is None or intervention_event.amount_minor_units is None:
        raise FinancialContractError("unknown baseline/intervention is not zero")
    if baseline_event.currency != intervention_event.currency:
        raise FinancialContractError("cross-currency counterfactual rejected")
    unit = f"{baseline_event.currency} minor currency units"
    delta = baseline_event.amount_minor_units - intervention_event.amount_minor_units
    return FinancialMeasure(Decimal(delta), unit, EvidenceClass.COUNTERFACTUAL_MODEL, VerificationStatus.PENDING)


def counterfactual_savings(
    *,
    baseline_event: FinancialEvent,
    intervention_event: FinancialEvent,
    baseline_evidence: BillingEvidence,
    intervention_evidence: BillingEvidence,
    scope_ref: str,
    quality_equivalence_ref: str,
    billing_evidence_verifier: Any = None,
    independent_verifier: Any = None,
) -> SavingsAssessment:
    """Calculate one-identity, one-lane savings only after authoritative reconciliation.

    The verifier must independently validate the exact reconciliation packet.
    No verifier means BLOCKED; no numeric verified-savings value is emitted.
    """
    if baseline_event.identity_id != intervention_event.identity_id:
        raise FinancialContractError("cross-identity counterfactual rejected")
    if baseline_event.lane != intervention_event.lane:
        raise FinancialContractError("cross-lane counterfactual rejected")
    if baseline_event.currency != intervention_event.currency:
        raise FinancialContractError("cross-currency counterfactual rejected")
    if baseline_event.amount_minor_units is None or intervention_event.amount_minor_units is None:
        raise FinancialContractError("unknown baseline/intervention is not zero")
    if not scope_ref or not quality_equivalence_ref:
        raise FinancialContractError("counterfactual scope and quality-equivalence evidence are required")
    base = reconcile_identity_event(baseline_event, baseline_evidence, evidence_verifier=billing_evidence_verifier)
    intervention = reconcile_identity_event(intervention_event, intervention_evidence, evidence_verifier=billing_evidence_verifier)
    if independent_verifier is None or not callable(independent_verifier):
        raise FinancialContractError("independent financial verifier unavailable: BLOCKED")
    savings = baseline_event.amount_minor_units - intervention_event.amount_minor_units
    packet = {
        "identity_id": baseline_event.identity_id,
        "lane": baseline_event.lane.value,
        "currency": baseline_event.currency,
        "baseline_evidence_ref": baseline_evidence.evidence_ref,
        "intervention_evidence_ref": intervention_evidence.evidence_ref,
        "baseline_minor_units": baseline_event.amount_minor_units,
        "intervention_minor_units": intervention_event.amount_minor_units,
        "savings_minor_units": savings,
        "scope_ref": scope_ref,
        "quality_equivalence_ref": quality_equivalence_ref,
    }
    if independent_verifier(packet) is not True:
        raise FinancialContractError("independent savings verification failed: UNVERIFIABLE")
    unit = f"{baseline_event.currency} minor currency units"
    lane_evidence = {
        FinancialLane.API_TOKEN: EvidenceClass.AUTHORITATIVE_BILLING,
        FinancialLane.SUBSCRIPTION: EvidenceClass.AUTHORITATIVE_SUBSCRIPTION,
        FinancialLane.INTERNAL_SERVING: EvidenceClass.AUTHORITATIVE_INTERNAL_COST,
    }[baseline_event.lane]
    projected_value = baseline_event.amount_minor_units - intervention_event.amount_minor_units
    return SavingsAssessment(
        baseline_event.identity_id, baseline_event.lane, baseline_event.currency,
        FinancialMeasure(Decimal(baseline_event.amount_minor_units), unit, lane_evidence, VerificationStatus.RECONCILED),
        FinancialMeasure(Decimal(intervention_event.amount_minor_units), unit, lane_evidence, VerificationStatus.RECONCILED),
        FinancialMeasure(Decimal(projected_value), unit, EvidenceClass.COUNTERFACTUAL_MODEL, VerificationStatus.PENDING),
        FinancialMeasure(Decimal(projected_value), unit, EvidenceClass.COUNTERFACTUAL_MODEL, VerificationStatus.UNVERIFIABLE),
        FinancialMeasure(Decimal(base.value - intervention.value), unit, lane_evidence, VerificationStatus.RECONCILED),
        FinancialMeasure(Decimal(savings), unit, lane_evidence, VerificationStatus.INDEPENDENTLY_VERIFIED),
        scope_ref, quality_equivalence_ref,
    )

class IdentityFinancialLedger:
    """One independent JSONL hash chain per opaque identity; no shared chain or pooling.

    The in-process lock is not a multi-process lock. Deployments must serialize
    writers per identity or replace this storage adapter with a proven lock service.
    """
    def __init__(self, root: str | os.PathLike[str], identity_id: str) -> None:
        self.identity_id = _identity(identity_id)
        self.root = Path(root)
        self.path = self.root / "identities" / blake3(identity_id.encode()).hexdigest() / "financial.jsonl"
        # Preserve a pre-policy SHA-256-derived directory without recomputing
        # or rewriting that historical locator. Discover it by the bound identity.
        if not self.path.exists():
            identities_root = self.root / "identities"
            matches = []
            if identities_root.exists():
                for candidate in identities_root.glob("*/financial.jsonl"):
                    try:
                        with candidate.open("rb") as stream:
                            first_line = stream.readline()
                        if not first_line.endswith(b"\n"):
                            raise FinancialContractError(
                                "existing identity ledger has an incomplete first record"
                            )
                        first_entry = json.loads(first_line)
                        if not isinstance(first_entry, dict) or not isinstance(first_entry.get("identity_id"), str):
                            raise FinancialContractError(
                                "existing identity ledger cannot be safely classified"
                            )
                        if first_entry.get("identity_id") == self.identity_id:
                            matches.append(candidate)
                    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise FinancialContractError(
                            "existing identity ledger cannot be safely classified; refusing a new path"
                        ) from exc
            if len(matches) > 1:
                raise FinancialContractError("multiple existing ledgers found for the same identity")
            if matches:
                self.path = matches[0]

    def append(self, event: FinancialEvent) -> dict[str, Any]:
        if not isinstance(event, FinancialEvent):
            raise TypeError("IdentityFinancialLedger accepts FinancialEvent only")
        if event.identity_id != self.identity_id:
            raise FinancialContractError("event identity does not match ledger binding")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        key = str(self.path)
        with _LOCKS_GUARD:
            lock = _LOCKS.setdefault(key, threading.RLock())
        with lock:
            state = self.verify()
            if not state["valid"]:
                raise FinancialContractError("refusing append to an invalid identity ledger")
            previous = state["head_hash"]
            seen_event_ids: set[str] = set()
            if self.path.exists():
                for existing in self.iter_entries():
                    if existing.get("identity_id") != self.identity_id:
                        raise FinancialContractError("identity contamination detected in ledger")
                    if existing.get("event_id") in seen_event_ids:
                        raise FinancialContractError("duplicate event_id already exists in identity ledger")
                    seen_event_ids.add(existing.get("event_id"))
                    previous = existing["entry_hash"]
            if event.event_id in seen_event_ids:
                raise FinancialContractError("duplicate event_id rejected")
            body = event.to_mapping()
            body["hash_algorithm"] = "blake3"
            body["hash_profile"] = BLAKE3_PROFILE
            body["prev_hash"] = previous
            digest = _financial_entry_hash(body, BLAKE3_PROFILE)
            entry = {**body, "entry_hash": digest}
            raw = json.dumps(entry, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                if os.write(fd, raw) != len(raw):
                    raise OSError("short financial ledger write")
                os.fsync(fd)
            finally:
                os.close(fd)
            return entry

    def iter_entries(self) -> Iterable[dict[str, Any]]:
        if not self.path.exists():
            return ()
        def rows():
            # JSONL records must be newline-terminated. Otherwise a later append
            # would concatenate bytes onto the last record and corrupt the chain.
            with self.path.open("rb") as stream:
                for number, raw in enumerate(stream, 1):
                    if not raw.endswith(b"\n"):
                        raise FinancialContractError(
                            f"line {number}: incomplete trailing record"
                        )
                    try:
                        yield json.loads(raw)
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        raise FinancialContractError(
                            f"line {number}: invalid JSON record"
                        ) from exc
        return rows()

    def verify(self) -> dict[str, Any]:
        errors: list[str] = []
        previous = None
        active_profile = None
        count = 0
        try:
            entries = list(self.iter_entries())
            if not entries:
                return {"valid": True, "entries": 0, "head_hash": GENESIS, "errors": ()}
            for number, entry in enumerate(entries, 1):
                if entry.get("identity_id") != self.identity_id:
                    errors.append(f"line {number}: identity binding mismatch")
                    break
                try:
                    profile = _financial_profile(entry)
                except FinancialContractError as exc:
                    errors.append(f"line {number}: {exc}")
                    break
                if active_profile is None:
                    previous = LEGACY_GENESIS if profile == LEGACY_SHA256_PROFILE else GENESIS
                    active_profile = profile
                else:
                    ranks = {
                        LEGACY_SHA256_PROFILE: 0,
                        LEGACY_BLAKE3_PROFILE: 1,
                        BLAKE3_PROFILE: 2,
                    }
                    if ranks[profile] < ranks[active_profile]:
                        errors.append(f"line {number}: hash-profile downgrade rejected")
                        break
                    active_profile = profile
                digest = entry.get("entry_hash")
                body = {k: v for k, v in entry.items() if k != "entry_hash"}
                expected = _financial_entry_hash(body, profile)
                if entry.get("prev_hash") != previous or digest != expected:
                    errors.append(f"line {number}: chain integrity failure")
                    break
                FinancialEvent.from_mapping({
                    k: v for k, v in body.items()
                    if k not in {"prev_hash", "hash_algorithm", "hash_profile"}
                })
                previous, count = digest, count + 1
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"ledger verification failed: {type(exc).__name__}: {exc}")
        if previous is None:
            previous = GENESIS
        return {"valid": not errors, "entries": count, "head_hash": previous, "errors": tuple(errors)}



def validate_model_temperature(value: Decimal | str | int) -> Decimal:
    temperature = _decimal(value, "temperature")
    if temperature < 0 or temperature > MAX_MODEL_TEMPERATURE:
        raise FinancialContractError("temperature must be between 0 and 0.3 inclusive")
    return temperature


# Backward-compatible spelling retained for the initial ULPA-FIN-001 draft.
validate_temperature = validate_model_temperature
