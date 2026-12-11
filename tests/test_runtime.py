from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from ulpa.contracts import AuditEvent, EvidenceGranularity
from ulpa.ledger import HashChainLedger
from ulpa.runtime import ProviderInvocationRecorder, RuntimeAuditWriteError


def event_factory(context, started, completed, result, error):
    return AuditEvent.from_mapping({
        "event_id": str(uuid4()), "observed_at": completed,
        "invocation_ref": context.invocation_ref, "question_ref": context.question_ref,
        "provider": context.provider, "model": context.model,
        "event_type": "PROVIDER_INVOCATION",
        "invocation_status": "FAIL" if error else "PASS",
        "evidence_status": "UNVERIFIABLE",
    })


def verified_factory(context, started, completed, result, error):
    from dataclasses import replace
    from ulpa.contracts import EvidenceStatus, InvocationStatus
    base = event_factory(context, started, completed, result, error)
    return replace(
        base, evidence_status=EvidenceStatus.VERIFIED,
        evidence_granularity=EvidenceGranularity.INVOCATION,
        measurement_source="provider_usage_export",
        evidence_ref="evidence_" + "e" * 32, input_tokens=1,
        invocation_status=InvocationStatus.PASS,
    )


class RuntimeRecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = HashChainLedger(Path(self.tmp.name) / "scar.jsonl")
        self.recorder = ProviderInvocationRecorder(self.ledger)

    def tearDown(self):
        self.tmp.cleanup()

    def test_records_one_event_for_successful_call_without_response_content(self):
        result = self.recorder.invoke(
            question_ref="question_" + "q" * 32, provider="openai",
            model="exact-model-id", call=lambda: {"text": "not persisted"},
            event_factory=event_factory,
        )
        self.assertEqual(result, {"text": "not persisted"})
        self.assertEqual(self.ledger.verify().entries, 1)
        entry = next(self.ledger.iter_entries())
        self.assertNotIn("text", entry)
        self.assertEqual(entry["provider"], "openai")

    def test_records_failed_call_then_reraises_original_error(self):
        def fail():
            raise RuntimeError("provider failed")
        with self.assertRaisesRegex(RuntimeError, "provider failed"):
            self.recorder.invoke(
                question_ref="question_" + "q" * 32, provider="anthropic",
                model="exact-model-id", call=fail, event_factory=event_factory,
            )
        self.assertEqual(next(self.ledger.iter_entries())["invocation_status"], "FAIL")

    def test_unverified_claim_is_downgraded_and_quarantined(self):
        self.recorder.invoke(
            question_ref="question_" + "q" * 32, provider="xai",
            model="exact-model-id", call=lambda: "ok", event_factory=verified_factory,
        )
        entry = next(self.ledger.iter_entries())
        self.assertEqual(entry["evidence_status"], "UNVERIFIABLE")
        self.assertEqual(entry["invocation_status"], "QUARANTINE")

    def test_independent_verifier_can_accept_verified_evidence(self):
        self.recorder.invoke(
            question_ref="question_" + "q" * 32, provider="openai",
            model="exact-model-id", call=lambda: "ok", event_factory=verified_factory,
            evidence_verifier=lambda event: True,
        )
        self.assertEqual(next(self.ledger.iter_entries())["evidence_status"], "VERIFIED")

    def test_identity_mismatch_fails_closed_without_append(self):
        def mismatch(context, started, completed, result, error):
            from dataclasses import replace
            return replace(event_factory(context, started, completed, result, error),
                           invocation_ref="inv_" + "x" * 32)
        with self.assertRaises(RuntimeAuditWriteError):
            self.recorder.invoke(
                question_ref="question_" + "q" * 32, provider="openai",
                model="exact-model-id", call=lambda: "ok", event_factory=mismatch,
            )
        self.assertEqual(self.ledger.verify().entries, 0)


if __name__ == "__main__":
    unittest.main()
