from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from ulpa.contracts import AuditEvent, EvidenceGranularity
from ulpa.ledger import HashChainLedger


def event(**changes):
    values = {
        "event_id": str(uuid4()),
        "observed_at": "2026-12-11T12:00:00Z",
        "invocation_ref": "inv_" + "a" * 32,
        "question_ref": "qst_" + "b" * 32,
        "provider": "provider.example",
        "model": "model-exact-v1",
        "event_type": "PROVIDER_INVOCATION",
        "invocation_status": "PASS",
        "evidence_status": "PENDING",
        "input_tokens": None,
        "output_tokens": None,
        "cost_microunits": None,
        "currency": None,
    }
    values.update(changes)
    return AuditEvent.from_mapping(values)


class ContractTests(unittest.TestCase):
    def test_rejects_prompt_content(self):
        with self.assertRaisesRegex(ValueError, "forbidden"):
            event(prompt="never store this")

    def test_rejects_cost_without_currency(self):
        with self.assertRaisesRegex(ValueError, "currency"):
            event(cost_microunits=500)

    def test_rejects_billed_cost_without_billing_evidence(self):
        with self.assertRaisesRegex(ValueError, "billing evidence"):
            event(cost_microunits=500, currency="USD")

    def test_rejects_discard_count_without_measurement_source(self):
        with self.assertRaisesRegex(ValueError, "measurement_source"):
            event(discarded_tokens=25)

    def test_verified_event_requires_invocation_level_evidence(self):
        with self.assertRaisesRegex(ValueError, "INVOCATION evidence_granularity"):
            event(evidence_status="VERIFIED")

    def test_retry_and_reply_counts_require_measurement_evidence(self):
        with self.assertRaisesRegex(ValueError, "measurement_source and evidence_ref"):
            event(retry_count=1)

    def test_null_is_preserved(self):
        self.assertIsNone(event().to_mapping()["input_tokens"])


class LedgerTests(unittest.TestCase):
    def test_append_and_verify(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger = HashChainLedger(Path(directory) / "events.jsonl")
            ledger.append(event())
            ledger.append(event())
            result = ledger.verify()
            self.assertTrue(result.valid)
            self.assertEqual(result.entries, 2)
            self.assertEqual(len(result.head_hash), 64)

    def test_new_entries_are_b3_and_sha256_records_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            ledger = HashChainLedger(path)
            entry = ledger.append(event())
            self.assertEqual(entry["hash_algorithm"], "blake3")
            self.assertEqual(len(entry["entry_hash"]), 64)
            self.assertTrue(ledger.verify().valid)

            legacy = {
                "hash_algorithm": "sha256",
                "prev_hash": "0" * 64,
                "entry_hash": "0" * 64,
            }
            path.write_text(json.dumps(legacy) + "\\n", encoding="utf-8")
            result = ledger.verify()
            self.assertFalse(result.valid)
            self.assertIn("non-BLAKE3", " ".join(result.errors))

    def test_detects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            ledger = HashChainLedger(path)
            ledger.append(event())
            record = json.loads(path.read_text(encoding="utf-8"))
            record["provider"] = "tampered.example"
            path.write_text(json.dumps(record) + "\n", encoding="utf-8")
            result = ledger.verify()
            self.assertFalse(result.valid)
            self.assertTrue(any("hash mismatch" in item for item in result.errors))

    def test_model_comparison_only_counts_verified_invocation_evidence(self):
        verified = event(
            evidence_status="VERIFIED",
            evidence_granularity=EvidenceGranularity.INVOCATION.value,
            measurement_source="provider_usage_export",
            evidence_ref="evidence_" + "c" * 32,
            input_tokens=100,
            output_tokens=20,
            reply_count=1,
            retry_count=1,
            cost_microunits=125000,
            currency="USD",
            billing_evidence_kind="PROVIDER_BILLING_EXPORT",
            billing_evidence_ref="invoice_" + "e" * 32,
        )
        pending = event(
            evidence_status="PENDING",
            measurement_source="runtime_meter",
            evidence_ref="pending_" + "d" * 32,
            input_tokens=999,
            output_tokens=999,
            retry_count=8,
            cost_microunits=999999,
            currency="USD",
            billing_evidence_kind="PROVIDER_BILLING_EXPORT",
            billing_evidence_ref="pending_invoice_" + "f" * 24,
        )
        with tempfile.TemporaryDirectory() as directory:
            ledger = HashChainLedger(Path(directory) / "events.jsonl")
            ledger.append(verified)
            ledger.append(pending)

            report = ledger.verified_model_comparison()

        model = report["models"][0]
        self.assertEqual(model["verified_invocations"], 1)
        self.assertEqual(model["known_totals"]["input_tokens"], 100)
        self.assertEqual(model["complete_totals"]["input_tokens"], 100)
        self.assertEqual(model["known_totals"]["retry_count"], 1)
        self.assertIsNone(model["complete_totals"]["cached_input_tokens"])
        self.assertEqual(model["cost_microunits_by_currency"]["USD"], 125000)
        self.assertTrue(model["cost_total_complete"])
        self.assertEqual(report["excluded_events"], 1)
        self.assertIsNone(report["ranking"])


if __name__ == "__main__":
    unittest.main()
