from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from ulpa.contracts import AuditEvent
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

    def test_rejects_discard_count_without_measurement_source(self):
        with self.assertRaisesRegex(ValueError, "measurement_source"):
            event(discarded_tokens=25)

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


if __name__ == "__main__":
    unittest.main()
