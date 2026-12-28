from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from ulpa.contracts import AuditEvent
from ulpa.ledger import HashChainLedger
from ulpa.runtime import ProviderInvocationRecorder


def event_factory(context, started, completed, result, error):
    return AuditEvent.from_mapping({
        "event_id": str(uuid4()),
        "observed_at": completed,
        "invocation_ref": context.invocation_ref,
        "question_ref": context.question_ref,
        "provider": context.provider,
        "model": context.model,
        "event_type": "PROVIDER_INVOCATION",
        "invocation_status": "FAIL" if error else "PASS",
        "evidence_status": "UNVERIFIABLE",
    })


class TurnCorrelationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = HashChainLedger(Path(self.tmp.name) / "ulpa.jsonl")
        self.recorder = ProviderInvocationRecorder(self.ledger)

    def tearDown(self):
        self.tmp.cleanup()

    def test_invocation_is_bound_to_session_and_turn(self):
        session_ref = str(uuid4())
        turn_ref = str(uuid4())
        self.recorder.invoke(
            question_ref=str(uuid4()),
            provider="local-inference-adapter",
            model="local-text",
            call=lambda: "response is not persisted",
            event_factory=event_factory,
            session_ref=session_ref,
            turn_ref=turn_ref,
            turn_sequence=7,
        )
        self.assertTrue(self.ledger.verify().valid)
        entry = next(self.ledger.iter_entries())
        self.assertEqual(entry["schema_version"], "ulpa.event/1.1")
        self.assertEqual(entry["session_ref"], session_ref)
        self.assertEqual(entry["turn_ref"], turn_ref)
        self.assertEqual(entry["turn_sequence"], 7)
        self.assertEqual(entry["billing_status"], "UNVERIFIABLE")
        self.assertIsNone(entry["cost_microunits"])
        payload = {key: value for key, value in entry.items() if key not in {"prev_hash", "entry_hash", "hash_algorithm", "hash_profile"}}
        parsed = AuditEvent.from_mapping(payload)
        self.assertEqual(parsed.session_ref, session_ref)
        self.assertEqual(parsed.turn_sequence, 7)

    def test_ledger_sequence_envelope_is_accepted_for_node_interop(self):
        event = AuditEvent.from_mapping({
            "schema_version": "ulpa.event/1.1",
            "event_id": str(uuid4()),
            "observed_at": "2026-12-22T00:00:00Z",
            "invocation_ref": str(uuid4()),
            "question_ref": str(uuid4()),
            "provider": "local-inference-adapter",
            "model": "local-text",
            "event_type": "PROVIDER_INVOCATION",
            "invocation_status": "PASS",
            "evidence_status": "UNVERIFIABLE",
            "session_ref": str(uuid4()),
            "turn_ref": str(uuid4()),
            "turn_sequence": 1,
            "sequence": 1,
            "currency": "USD",
            "billing_status": "UNVERIFIABLE",
        })
        self.assertEqual(event.sequence, 1)

    def test_partial_turn_context_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "supplied together"):
            self.recorder.invoke(
                question_ref=str(uuid4()),
                provider="local-inference-adapter",
                model="local-text",
                call=lambda: "ok",
                event_factory=event_factory,
                session_ref=str(uuid4()),
            )


if __name__ == "__main__":
    unittest.main()
