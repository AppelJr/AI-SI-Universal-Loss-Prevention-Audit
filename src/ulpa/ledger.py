"""Append-only JSONL hash chain; integrity is not signer or provider authentication."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from .contracts import AuditEvent

_GENESIS = "0" * 64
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


def _hash(body: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(body)).hexdigest()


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
            body["prev_hash"] = state.head_hash
            entry = {**body, "entry_hash": _hash(body)}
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
        previous, count, errors = _GENESIS, 0, []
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
                    digest, prior = entry.get("entry_hash"), entry.get("prev_hash")
                    body = {k: v for k, v in entry.items() if k != "entry_hash"}
                    if prior != previous:
                        errors.append(f"line {number}: previous hash mismatch")
                        break
                    if not isinstance(digest, str) or digest != _hash(body):
                        errors.append(f"line {number}: entry hash mismatch")
                        break
                    previous, count = digest, count + 1
        except OSError as exc:
            errors.append(f"ledger read failed: {type(exc).__name__}")
        return LedgerVerification(not errors, count, previous, tuple(errors))

    def iter_entries(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return iter(())
        def generate() -> Iterator[dict[str, Any]]:
            with self.path.open(encoding="utf-8") as stream:
                for line in stream:
                    yield json.loads(line)
        return generate()
