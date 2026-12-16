from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ulpa import signing


class _FakeSignature:
    def __init__(self, algorithm, secret_key=None):
        if algorithm != "ML-DSA-87":
            raise AssertionError("algorithm downgrade")
        self.secret_key = secret_key

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def sign_with_ctx_str(self, message, context):
        if not self.secret_key or context != b"ULPA-PACKET-SIGNATURE/1.0":
            raise AssertionError("missing key or wrong ML-DSA context")
        return b"fake-signature:" + context + message[:8]

    def verify_with_ctx_str(self, message, signature, context, public_key):
        return (
            signature == b"fake-signature:" + context + message[:8]
            and context == b"ULPA-PACKET-SIGNATURE/1.0"
            and public_key == b"trusted-public"
        )


class _FakeOQS:
    Signature = _FakeSignature


class LibOQSSigningTests(unittest.TestCase):
    def test_sign_and_verify_use_mldsa87(self):
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / "mldsa87.sk"
            key.write_bytes(b"fixture-private-key")
            if os.name == "posix":
                key.chmod(0o600)
            packet = {"schema": "ulpa-loss-packet-v1", "rows": [], "totals": {}}
            with patch.object(signing, "_oqs_module", return_value=_FakeOQS):
                envelope = signing.sign_packet(packet, private_key_path=key, key_id="test-key")
                self.assertEqual(envelope["algorithm"], "ML-DSA-87")
                self.assertTrue(signing.verify_packet(packet, envelope, public_key=b"trusted-public"))
                changed = {**packet, "rows": [{"input_tokens": 1}]}
                self.assertFalse(signing.verify_packet(changed, envelope, public_key=b"trusted-public"))

    def test_rejects_weak_private_key_permissions(self):
        if os.name != "posix":
            self.skipTest("POSIX file mode semantics unavailable")
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory) / "mldsa87.sk"
            key.write_bytes(b"fixture-private-key")
            key.chmod(0o644)
            with self.assertRaises(signing.LibOQSError):
                signing.load_private_key(key)

    def test_rejects_packet_with_embedded_signature(self):
        with self.assertRaises(ValueError):
            signing.sign_packet({"signature": "legacy-hmac"}, private_key_path="unused", key_id="k")

    def test_missing_liboqs_fails_closed(self):
        with patch.object(signing, "_oqs_module", side_effect=signing.LibOQSError("missing")):
            self.assertFalse(signing.verify_packet(
                {"rows": []},
                {"schema": signing.SIGNATURE_SCHEMA, "algorithm": signing.ALGORITHM,
                 "key_id": "k", "signature": "AA=="},
                public_key=b"pub",
            ))


if __name__ == "__main__":
    unittest.main()
