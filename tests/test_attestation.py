from __future__ import annotations

import unittest
from typing import Any, Mapping

from ulpa.attestation import (
    AttestationStatus,
    attest_numeric_event,
    try_load_gateone_persistent_ledger,
)


class _UnsignedSink:
    def __init__(self):
        self.appended = False

    def append_event(self, event_type: str, *, actor: str, metadata: Mapping[str, Any], **kwargs: Any) -> Any:
        self.appended = True
        class Event:
            sequence = 0
            event_hash = "abc"
            hash_algorithm = "BLAKE3-512"
            signature = ""
        return Event()


class _RaisingSink:
    def append_event(self, event_type: str, *, actor: str, metadata: Mapping[str, Any], **kwargs: Any) -> Any:
        raise RuntimeError("no device key")


class _SignedShapeSink:
    def __init__(self):
        self.appended = False

    def append_event(self, event_type: str, *, actor: str, metadata: Mapping[str, Any], **kwargs: Any) -> Any:
        self.appended = True
        class Event:
            sequence = 3
            event_hash = "d" * 128
            hash_algorithm = "BLAKE3-512"
            signature = "signature-shaped-test-fixture-not-cryptographic-proof"
        return Event()


class AttestationTests(unittest.TestCase):
    def test_missing_sink_is_not_run(self) -> None:
        receipt = attest_numeric_event(None, {"event_id": "x"})
        self.assertEqual(receipt.status, AttestationStatus.NOT_RUN)

    def test_missing_independent_verifier_blocks_before_append(self) -> None:
        sink = _SignedShapeSink()
        receipt = attest_numeric_event(sink, {"event_id": "x"})
        self.assertEqual(receipt.status, AttestationStatus.BLOCKED)
        self.assertFalse(sink.appended)

    def test_unsigned_event_is_failed(self) -> None:
        sink = _UnsignedSink()
        receipt = attest_numeric_event(sink, {"event_id": "x"}, lambda event: True)
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertFalse(receipt.signature_present)

    def test_sink_error_is_failed(self) -> None:
        receipt = attest_numeric_event(_RaisingSink(), {"event_id": "x"}, lambda event: True)
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertIn("RuntimeError", receipt.reason)

    def test_signature_presence_without_valid_verification_is_failed(self) -> None:
        receipt = attest_numeric_event(
            _SignedShapeSink(), {"event_id": "x"}, lambda event: False
        )
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertTrue(receipt.signature_present)

    def test_only_independent_verifier_true_produces_verified(self) -> None:
        receipt = attest_numeric_event(
            _SignedShapeSink(), {"event_id": "x"}, lambda event: True
        )
        self.assertEqual(receipt.status, AttestationStatus.VERIFIED)
        self.assertTrue(receipt.signature_present)
        self.assertEqual(receipt.sequence, 3)
        self.assertEqual(receipt.hash_algorithm, "BLAKE3-512")

    def test_256_bit_digest_cannot_claim_blake3_512(self) -> None:
        class ShortDigestSink:
            def append_event(self, event_type, *, actor, metadata, **kwargs):
                class Event:
                    sequence = 5
                    event_hash = "a" * 64
                    hash_algorithm = "BLAKE3-512"
                    signature = "signature-shaped-test-fixture"
                return Event()

        receipt = attest_numeric_event(ShortDigestSink(), {"event_id": "x"}, lambda event: True)
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertIn("512-bit", receipt.reason)

    def test_sha3_legacy_or_unknown_profile_cannot_be_claimed_as_new_scar(self) -> None:
        class LegacyProfileSink:
            def append_event(self, event_type, *, actor, metadata, **kwargs):
                class Event:
                    sequence = 4
                    event_hash = "legacy-hash"
                    hash_algorithm = "SHA3-512"
                    signature = "signature-shaped-test-fixture"
                return Event()

        receipt = attest_numeric_event(LegacyProfileSink(), {"event_id": "x"}, lambda event: True)
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertEqual(receipt.hash_algorithm, "SHA3-512")
        self.assertIn("BLAKE3-512", receipt.reason)

    def test_verifier_exception_is_failed(self) -> None:
        def reject(event):
            raise ValueError("bad signature")
        receipt = attest_numeric_event(_SignedShapeSink(), {"event_id": "x"}, reject)
        self.assertEqual(receipt.status, AttestationStatus.FAILED)
        self.assertIn("ValueError", receipt.reason)

    def test_gateone_import_absence_returns_none(self) -> None:
        sink = try_load_gateone_persistent_ledger(
            identity_id="id",
            storage_path="/tmp/scar-test.jsonl",
            root_of_trust=object(),
        )
        self.assertIsNone(sink)


if __name__ == "__main__":
    unittest.main()
