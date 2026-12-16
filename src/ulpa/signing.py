"""liboqs-backed ML-DSA-87 packet signing for ULPA.

The JSONL hash chain remains an integrity structure. This module supplies
asymmetric signer identity/authenticity for exported packets; it does not
replace the chain digest. HMAC and passphrase-derived signing keys are not used.
Private keys are provisioned outside the repository and loaded from a protected
file by a backend process. The browser must call that backend; Web Crypto/HMAC
is not an acceptable substitute for this signer.
"""
from __future__ import annotations

import base64
import json
import os
import stat
from pathlib import Path
from typing import Any, Mapping

ALGORITHM = "ML-DSA-87"
SIGNATURE_SCHEMA = "ulpa.packet-signature/1.0"
# FIPS 204 context-string domain separation; passed to liboqs directly.
CONTEXT = b"ULPA-PACKET-SIGNATURE/1.0"


class LibOQSError(RuntimeError):
    """liboqs is unavailable or the requested cryptographic operation failed."""


def canonical_json(value: Mapping[str, Any]) -> bytes:
    """Canonical UTF-8 JSON used as the exact signed packet representation."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _oqs_module():
    try:
        import oqs  # type: ignore[import-not-found]
    except ImportError as exc:
        raise LibOQSError(
            "liboqs-python is required; refusing HMAC or software fallback"
        ) from exc
    return oqs


def load_private_key(path: str | os.PathLike[str]) -> bytes:
    """Load a pre-provisioned private key; reject group/world-readable files."""
    key_path = Path(path)
    try:
        info = key_path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise LibOQSError("private key path must be a regular file")
        if os.name == "posix" and stat.S_IMODE(info.st_mode) & 0o077:
            raise LibOQSError("private key permissions must exclude group/other access")
        key = key_path.read_bytes()
    except OSError as exc:
        raise LibOQSError(f"cannot load ML-DSA private key: {type(exc).__name__}") from exc
    if not key:
        raise LibOQSError("ML-DSA private key is empty")
    return key


def sign_packet(
    packet: Mapping[str, Any],
    *,
    private_key_path: str | os.PathLike[str],
    key_id: str,
) -> dict[str, str]:
    """Return a detached ML-DSA-87 signature envelope for a packet.

    The packet itself is not mutated. Callers must exclude any prior signature
    field before calling. No key generation, HMAC, Ed25519 downgrade, or
    automatic algorithm fallback occurs here.
    """
    if not isinstance(key_id, str) or not key_id or len(key_id) > 256:
        raise ValueError("key_id must be a non-empty configured key identifier")
    if "signature" in packet:
        raise ValueError("packet must not contain an existing signature field")
    oqs = _oqs_module()
    secret_key = load_private_key(private_key_path)
    try:
        with oqs.Signature(ALGORITHM, secret_key=secret_key) as signer:
            signature = signer.sign_with_ctx_str(canonical_json(packet), CONTEXT)
    except Exception as exc:
        raise LibOQSError(f"liboqs ML-DSA-87 signing failed: {type(exc).__name__}") from exc
    if not isinstance(signature, bytes) or not signature:
        raise LibOQSError("liboqs returned no signature bytes")
    return {
        "schema": SIGNATURE_SCHEMA,
        "algorithm": ALGORITHM,
        "key_id": key_id,
        "signature": base64.b64encode(signature).decode("ascii"),
    }


def verify_packet(
    packet: Mapping[str, Any],
    envelope: Mapping[str, str],
    *,
    public_key: bytes,
) -> bool:
    """Verify the detached signature with the configured trusted public key."""
    if envelope.get("schema") != SIGNATURE_SCHEMA or envelope.get("algorithm") != ALGORITHM:
        return False
    if not isinstance(public_key, bytes) or not public_key:
        return False
    if "signature" in packet:
        return False
    try:
        signature = base64.b64decode(envelope["signature"], validate=True)
        if not signature:
            return False
        oqs = _oqs_module()
        with oqs.Signature(ALGORITHM) as verifier:
            return verifier.verify_with_ctx_str(
                canonical_json(packet), signature, CONTEXT, public_key
            ) is True
    except (KeyError, ValueError, TypeError, LibOQSError):
        return False
    except Exception:
        return False
