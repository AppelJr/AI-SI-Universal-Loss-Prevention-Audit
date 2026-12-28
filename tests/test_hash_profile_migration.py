from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from blake3 import blake3

from ulpa.ledger import (
    HashChainLedger,
    _BLAKE3_PROFILE,
    _LEGACY_BLAKE3_PROFILE,
    _LEGACY_GENESIS,
    _GENESIS as INVOCATION_GENESIS,
    _canonical,
    _hash,
)
from ulpa.financial import (
    BLAKE3_PROFILE,
    LEGACY_BLAKE3_PROFILE,
    LEGACY_GENESIS,
    GENESIS as FINANCIAL_GENESIS,
    EvidenceClass,
    FinancialEvent,
    FinancialLane,
    IdentityFinancialLedger,
    VerificationStatus,
)


class HashProfileMigrationTests(unittest.TestCase):
    @staticmethod
    def _event(identity: str, event_id: str) -> FinancialEvent:
        return FinancialEvent(
            event_id=event_id,
            identity_id=identity,
            observed_at="2026-12-28T00:00:00+00:00",
            lane=FinancialLane.SUBSCRIPTION,
            event_type="ACCRUAL",
            amount_minor_units=125,
            currency="USD",
            evidence_class=EvidenceClass.AUTHORITATIVE_SUBSCRIPTION,
            verification_status=VerificationStatus.PENDING,
            billing_evidence_ref="billing-test-ref",
            unit="USD minor currency units",
        )

    def test_invocation_ledger_verifies_legacy_sha256_then_blake3(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            legacy_body = {"event_ref": "legacy-sha256-1", "prev_hash": _LEGACY_GENESIS}
            legacy_entry = {
                **legacy_body,
                "entry_hash": hashlib.sha256(_canonical(legacy_body)).hexdigest(),
            }
            new_body = {
                "event_ref": "new-blake3-2",
                "hash_algorithm": "blake3",
                "hash_profile": _BLAKE3_PROFILE,
                "prev_hash": legacy_entry["entry_hash"],
            }
            new_entry = {**new_body, "entry_hash": _hash(new_body, _BLAKE3_PROFILE)}
            path.write_bytes(
                _canonical(legacy_entry) + b"\n" + _canonical(new_entry) + b"\n"
            )
            result = HashChainLedger(path).verify()
            self.assertTrue(result.valid, result.errors)
            self.assertEqual(result.entries, 2)
            self.assertEqual(result.head_hash, new_entry["entry_hash"])

    def test_invocation_ledger_rejects_sha256_downgrade_after_blake3(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            first_body = {
                "event_ref": "new-1",
                "hash_algorithm": "blake3",
                "hash_profile": _BLAKE3_PROFILE,
                "prev_hash": INVOCATION_GENESIS,
            }
            first = {**first_body, "entry_hash": _hash(first_body, _BLAKE3_PROFILE)}
            legacy_body = {"event_ref": "legacy-after-new", "prev_hash": first["entry_hash"]}
            legacy = {
                **legacy_body,
                "entry_hash": hashlib.sha256(_canonical(legacy_body)).hexdigest(),
            }
            path.write_bytes(_canonical(first) + b"\n" + _canonical(legacy) + b"\n")
            result = HashChainLedger(path).verify()
            self.assertFalse(result.valid)
            self.assertTrue(any("downgrade" in error for error in result.errors))

    def test_invocation_ledger_verifies_unversioned_blake3_then_versioned_blake3(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            legacy_body = {
                "event_ref": "legacy-blake3-1",
                "hash_algorithm": "blake3",
                "prev_hash": INVOCATION_GENESIS,
            }
            legacy_entry = {
                **legacy_body,
                "entry_hash": blake3(_canonical(legacy_body)).hexdigest(),
            }
            new_body = {
                "event_ref": "versioned-blake3-2",
                "hash_algorithm": "blake3",
                "hash_profile": _BLAKE3_PROFILE,
                "prev_hash": legacy_entry["entry_hash"],
            }
            new_entry = {
                **new_body,
                "entry_hash": _hash(new_body, _BLAKE3_PROFILE),
            }
            path.write_bytes(
                _canonical(legacy_entry) + b"\n" + _canonical(new_entry) + b"\n"
            )
            result = HashChainLedger(path).verify()
            self.assertTrue(result.valid, result.errors)
            self.assertEqual(result.entries, 2)

    def test_financial_ledger_preserves_legacy_sha256_then_appends_blake3(self):
        with tempfile.TemporaryDirectory() as directory:
            identity = "a" * 32
            legacy_path = Path(directory) / "identities" / "legacy-location" / "financial.jsonl"
            legacy_path.parent.mkdir(parents=True)
            old_event = self._event(identity, "legacy-event")
            legacy_body = {**old_event.to_mapping(), "prev_hash": LEGACY_GENESIS}
            legacy_digest = hashlib.sha256(
                json.dumps(legacy_body, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            legacy_entry = {**legacy_body, "entry_hash": legacy_digest}
            legacy_path.write_text(
                json.dumps(legacy_entry, sort_keys=True, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )

            ledger = IdentityFinancialLedger(directory, identity)
            self.assertEqual(ledger.path, legacy_path)
            self.assertTrue(ledger.verify()["valid"])

            ledger.append(self._event(identity, "new-event"))
            entries = list(ledger.iter_entries())
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[1]["hash_algorithm"], "blake3")
            self.assertEqual(entries[1]["hash_profile"], BLAKE3_PROFILE)
            self.assertTrue(ledger.verify()["valid"])

    def test_new_financial_ledger_uses_blake3_path_and_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            identity = "b" * 32
            ledger = IdentityFinancialLedger(directory, identity)
            self.assertEqual(ledger.path.parent.name, blake3(identity.encode()).hexdigest())
            ledger.append(self._event(identity, "fresh-event"))
            entry = next(iter(ledger.iter_entries()))
            self.assertEqual(entry["hash_algorithm"], "blake3")
            self.assertEqual(entry["hash_profile"], BLAKE3_PROFILE)
            self.assertTrue(ledger.verify()["valid"])

    def test_financial_ledger_verifies_unversioned_blake3_then_versioned_blake3(self):
        with tempfile.TemporaryDirectory() as directory:
            identity = "c" * 32
            ledger = IdentityFinancialLedger(directory, identity)
            ledger.path.parent.mkdir(parents=True, exist_ok=True)
            legacy_event = self._event(identity, "legacy-blake3-event")
            legacy_body = {
                **legacy_event.to_mapping(),
                "hash_algorithm": "blake3",
                "prev_hash": FINANCIAL_GENESIS,
            }
            legacy_digest = blake3(
                json.dumps(legacy_body, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            legacy_entry = {**legacy_body, "entry_hash": legacy_digest}
            ledger.path.write_text(
                json.dumps(legacy_entry, sort_keys=True, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            self.assertTrue(ledger.verify()["valid"])

            ledger.append(self._event(identity, "new-versioned-event"))
            entries = list(ledger.iter_entries())
            self.assertEqual(entries[1]["hash_profile"], BLAKE3_PROFILE)
            self.assertTrue(ledger.verify()["valid"])


if __name__ == "__main__":
    unittest.main()
