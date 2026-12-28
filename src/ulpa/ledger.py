"""Append-only JSONL hash chain; integrity is not signer or provider authentication."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping

from blake3 import blake3

from .contracts import AuditEvent
from .diamond import verify_invocation
from .pricing import RateCard

_LEGACY_GENESIS = "0" * 64
_LEGACY_SHA256_PROFILE = "ULPA-LEGACY-SHA256-UNVERSIONED-V0"
_LEGACY_BLAKE3_PROFILE = "ULPA-LEGACY-BLAKE3-UNVERSIONED-V0"
_BLAKE3_PROFILE = "ULPA-BLAKE3-256-V1"
_GENESIS = blake3(b"ULPA-LEDGER-GENESIS/2").hexdigest()
_LOCK = threading.RLock()


class LedgerVerificationError(RuntimeError):
    """Raised when an existing ledger fails integrity verification."""


@dataclass(frozen=True, slots=True)
class LedgerVerification:
    valid: bool
    entries: int
    head_hash: str
    errors: tuple[str, ...] = ()


def _canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _hash(body: dict[str, Any], profile: str = _BLAKE3_PROFILE) -> str:
    if profile in {_BLAKE3_PROFILE, _LEGACY_BLAKE3_PROFILE}:
        return blake3(_canonical(body)).hexdigest()
    if profile == _LEGACY_SHA256_PROFILE:
        return hashlib.sha256(_canonical(body)).hexdigest()
    raise ValueError(f"unsupported ULPA hash profile: {profile}")


class HashChainLedger:
    """Local append-only ledger. Requires a single writer process per file."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    def append(self, event: AuditEvent) -> dict[str, Any]:
        if not isinstance(event, AuditEvent):
            raise TypeError("append requires a validated AuditEvent")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            state = self.verify()
            if not state.valid:
                raise LedgerVerificationError("; ".join(state.errors))
            body = event.to_mapping()
            body["hash_algorithm"] = "blake3"
            body["hash_profile"] = _BLAKE3_PROFILE
            body["prev_hash"] = state.head_hash
            entry = {**body, "entry_hash": _hash(body, _BLAKE3_PROFILE)}
            line = _canonical(entry) + b"\n"
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                written = os.write(fd, line)
                if written != len(line):
                    raise OSError("short ledger write")
                os.fsync(fd)
            finally:
                os.close(fd)
            return entry

    def verify(self) -> LedgerVerification:
        if not self.path.exists():
            return LedgerVerification(True, 0, _GENESIS)
        previous, count, errors = None, 0, []
        active_profile = None
        try:
            with self.path.open("rb") as stream:
                for number, raw in enumerate(stream, 1):
                    if not raw.endswith(b"\n"):
                        errors.append(f"line {number}: incomplete trailing record")
                        break
                    try:
                        entry = json.loads(raw)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        errors.append(f"line {number}: invalid JSON")
                        break
                    if not isinstance(entry, dict):
                        errors.append(f"line {number}: record is not an object")
                        break
                    if "hash_profile" not in entry and "hash_algorithm" not in entry:
                        profile = _LEGACY_SHA256_PROFILE
                    elif entry.get("hash_algorithm") == "blake3" and "hash_profile" not in entry:
                        profile = _LEGACY_BLAKE3_PROFILE
                    elif entry.get("hash_algorithm") == "blake3" and entry.get("hash_profile") == _BLAKE3_PROFILE:
                        profile = _BLAKE3_PROFILE
                    else:
                        errors.append(f"line {number}: non-BLAKE3 or unknown application-ledger hash profile rejected")
                        break
                    if active_profile is None:
                        previous = _LEGACY_GENESIS if profile == _LEGACY_SHA256_PROFILE else _GENESIS
                        active_profile = profile
                    else:
                        ranks = {
                            _LEGACY_SHA256_PROFILE: 0,
                            _LEGACY_BLAKE3_PROFILE: 1,
                            _BLAKE3_PROFILE: 2,
                        }
                        if ranks[profile] < ranks[active_profile]:
                            errors.append(f"line {number}: hash-profile downgrade rejected")
                            break
                        active_profile = profile
                    digest, prior = entry.get("entry_hash"), entry.get("prev_hash")
                    body = {k: v for k, v in entry.items() if k != "entry_hash"}
                    if prior != previous:
                        errors.append(f"line {number}: previous hash mismatch")
                        break
                    if not isinstance(digest, str) or digest != _hash(body, profile):
                        errors.append(f"line {number}: entry hash mismatch")
                        break
                    previous, count = digest, count + 1
        except OSError as exc:
            errors.append(f"ledger read failed: {type(exc).__name__}")
        if previous is None:
            previous = _GENESIS
        return LedgerVerification(not errors, count, previous, tuple(errors))

    def iter_entries(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return iter(())
        def generate() -> Iterator[dict[str, Any]]:
            with self.path.open(encoding="utf-8") as stream:
                for line in stream:
                    yield json.loads(line)
        return generate()

    def verified_model_comparison(
        self, rate_cards: Mapping[tuple[str, str], RateCard] | None = None
    ) -> dict[str, Any]:
        """Return invocation-level comparisons; estimates and aggregate evidence are excluded."""
        state = self.verify()
        if not state.valid:
            raise LedgerVerificationError("; ".join(state.errors))

        groups: dict[tuple[str, str], dict[str, Any]] = {}
        excluded_by_dimension: dict[str, int] = {}
        excluded_events = 0
        numeric_fields = (
            "input_tokens", "output_tokens", "cached_input_tokens",
            "discarded_tokens", "correction_tokens", "reply_count", "retry_count",
        )
        for line_number, entry in enumerate(self.iter_entries(), 1):
            payload = {key: value for key, value in entry.items() if key not in {"prev_hash", "entry_hash", "hash_algorithm", "hash_profile"}}
            try:
                event = AuditEvent.from_mapping(payload)
            except (TypeError, ValueError) as exc:
                raise LedgerVerificationError(f"line {line_number}: invalid audit event: {exc}") from exc
            decision = verify_invocation(event)
            if not decision.accepted:
                excluded_events += 1
                dimension = decision.failed_dimension.value if decision.failed_dimension else "unknown"
                excluded_by_dimension[dimension] = excluded_by_dimension.get(dimension, 0) + 1
                continue

            key = (event.provider, event.model)
            group = groups.setdefault(key, {
                "provider": event.provider,
                "model": event.model,
                "verified_invocations": 0,
                "outcomes": {},
                "known_totals": {field: 0 for field in numeric_fields},
                "complete_totals": {field: None for field in numeric_fields},
                "measured_invocations": {field: 0 for field in numeric_fields},
                "unknown_invocations": {field: 0 for field in numeric_fields},
                "cost_microunits_by_currency": {},
                "cost_unknown_invocations": 0,
                "cost_total_complete": False,
                "published_list_price": _list_price_summary(rate_cards.get(key) if rate_cards else None),
            })
            group["verified_invocations"] += 1
            outcome = event.invocation_status.value
            group["outcomes"][outcome] = group["outcomes"].get(outcome, 0) + 1
            for field in numeric_fields:
                value = getattr(event, field)
                if value is None:
                    group["unknown_invocations"][field] += 1
                else:
                    group["known_totals"][field] += value
                    group["measured_invocations"][field] += 1

            if event.cost_microunits is None:
                group["cost_unknown_invocations"] += 1
            else:
                currency = event.currency
                group["cost_microunits_by_currency"][currency] = (
                    group["cost_microunits_by_currency"].get(currency, 0)
                    + event.cost_microunits
                )
            rate_card = rate_cards.get(key) if rate_cards else None
            if rate_card is not None:
                estimate = rate_card.calculate(event)
                price_summary = group["published_list_price"]
                if estimate.complete:
                    price_summary["complete_invocations"] += 1
                    price_summary["known_total_microunits"] += estimate.total_microunits
                else:
                    price_summary["incomplete_invocations"] += 1

        results = list(groups.values())
        results.sort(key=lambda result: (result["provider"], result["model"]))
        for result in results:
            for field, unknown in result["unknown_invocations"].items():
                if unknown == 0:
                    result["complete_totals"][field] = result["known_totals"][field]
            result["cost_total_complete"] = result["cost_unknown_invocations"] == 0
            price_summary = result["published_list_price"]
            if price_summary is not None and price_summary["incomplete_invocations"] == 0:
                price_summary["total_microunits"] = price_summary["known_total_microunits"]
        return {
            "models": results,
            "excluded_events": excluded_events,
            "excluded_by_dimension": excluded_by_dimension,
            "ranking": None,
        }


def _list_price_summary(rate_card: RateCard | None) -> dict[str, Any] | None:
    if rate_card is None:
        return None
    return {
        "basis": "PUBLISHED_LIST_PRICE_ESTIMATE",
        "currency": rate_card.currency,
        "input_microunits_per_million": rate_card.input_microunits_per_million,
        "output_microunits_per_million": rate_card.output_microunits_per_million,
        "source_url": rate_card.source_url,
        "effective_at": rate_card.effective_at,
        "retrieved_at": rate_card.retrieved_at,
        "complete_invocations": 0,
        "incomplete_invocations": 0,
        "known_total_microunits": 0,
        "total_microunits": None,
    }

# Separate identity-bound financial ledger; it does not share this legacy event chain.
from .financial import IdentityFinancialLedger
