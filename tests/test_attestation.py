from __future__ import annotations

import unittest
from typing import Any, Mapping

from ulpa.attestation import (
    AttestationStatus,
    attest_numeric_event,
    try_load_gateone_persistent_ledger,
)


class _UnsignedSink:
    def append_event(self, event_type: str, *, actor: str, metadata: Mapping[str, Any], **kwargs: Any) -> Any:
        class E:
            sequence = 0
            event_hash = "abc"
            signature = ""
        return E()


class _RaisingSink:
    def append_event(self, event_type: str, *, actor: str, metadata: Mapping[str, Any], **kwargs: Any) -> Any:
        raise RuntimeError("no device key")


class _SignedSink:
    def append_event(self, event_type: str, *, actor: str, metadata: Mapping[str, Any], **kwargs: Any) -> Any:
        class E:
            sequence = 3
            event_hash = "deadbeef"
            signature = "real-signature-material"
        return E()


class AttestationTests(unittest.TestCase):
    def test_missing_sink_is_not_run(self) -> None:
        receipt = attest_numeric_event(None, {"event_id": "x", "provider": "p", "model": "m"})
        self.assertEqual(receipt.status, AttestationStatus.NOT_RUN)

    def test_unsigned_event_is_failed(self) -> None:
        receipt = attest_numeric_event(_UnsignedSink(), {"event_id": "x"})
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertFalse(receipt.signature_present)

    def test_sink_error_is_failed(self) -> None:
        receipt = attest_numeric_event(_RaisingSink(), {"event_id": "x"})
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertIn("no device key", receipt.reason)

    def test_signed_event_is_verified(self) -> None:
        receipt = attest_numeric_event(_SignedSink(), {"event_id": "x", "input_tokens": 1})
        self.assertEqual(receipt.status, AttestationStatus.VERIFIED)
        self.assertTrue(receipt.signature_present)
        self.assertEqual(receipt.sequence, 3)

    def test_gateone_import_absence_returns_none(self) -> None:
        # Without sovereignty_core installed this must return None, never raise as success.
        sink = try_load_gateone_persistent_ledger(
            identity_id="id",
            storage_path="/tmp/scar-test.jsonl",
            root_of_trust=object(),
        )
        self.assertIsNone(sink)


if __name__ == "__main__":
    unittest.main()
