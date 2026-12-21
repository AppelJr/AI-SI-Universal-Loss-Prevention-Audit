"""Authenticated loopback API for the canonical ULPA ledger.

The production topology is TLS ingress on 443 -> this loopback-only service on
9880. This process never binds a public interface and never terminates TLS.
Provider adapters, billing verification, and signed SCAR remain separate gates.
"""
from __future__ import annotations

import hmac
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .contracts import AuditEvent, EvidenceStatus
from .ledger import HashChainLedger, LedgerVerificationError

MAX_BODY = 64 * 1024
API_VERSION = "ulpa-http/1.1"
_WRITE_LOCK = threading.RLock()
_LOOPBACK_HOST = "127.0.0.1"
_DEFAULT_PORT = 9880


def _event_view(entry: dict[str, Any]) -> dict[str, Any]:
    """Return only canonical ULPA fields plus hash-chain linkage."""
    allowed = set(AuditEvent.__dataclass_fields__) | {"prev_hash", "entry_hash"}
    return {key: value for key, value in entry.items() if key in allowed}


def create_server(
    ledger_path: str | os.PathLike[str],
    token: str,
    *,
    host: str = _LOOPBACK_HOST,
    port: int = _DEFAULT_PORT,
) -> ThreadingHTTPServer:
    if host != _LOOPBACK_HOST:
        raise ValueError("ULPA_API_LOOPBACK_BIND_REQUIRED")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        if port != 0:
            raise ValueError("ULPA_API_PORT_OUT_OF_RANGE")
    if not isinstance(token, str) or len(token.encode("utf-8")) < 32:
        raise ValueError("ULPA_API_TOKEN_MUST_BE_AT_LEAST_32_BYTES")

    ledger = HashChainLedger(ledger_path)
    dashboard_root = Path(__file__).resolve().parent / "dashboard"
    dashboard_assets = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/dashboard": ("index.html", "text/html; charset=utf-8"),
        "/dashboard/": ("index.html", "text/html; charset=utf-8"),
        "/dashboard/style.css": ("style.css", "text/css; charset=utf-8"),
        "/dashboard/app.js": ("app.js", "text/javascript; charset=utf-8"),
    }

    class Handler(BaseHTTPRequestHandler):
        server_version = "ULPA/1.1"
        sys_version = ""

        def log_message(self, _format: str, *_args: Any) -> None:
            # Never log request bodies, headers, opaque references, or tokens.
            return

        def _json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(raw)

        def _authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            expected = "Bearer " + token
            return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))

        def _state(self) -> dict[str, Any]:
            result = ledger.verify()
            exists = Path(ledger.path).exists()
            if not result.valid:
                raise LedgerVerificationError("; ".join(result.errors))
            return {
                "schema": API_VERSION,
                "ledger_present": exists,
                "entries": result.entries,
                "head_hash": result.head_hash,
                "integrity": "VALID" if exists else "NOT_RUN",
            }

        def _dashboard_asset(self, path: str) -> bool:
            asset = dashboard_assets.get(path)
            if asset is None:
                return False
            filename, content_type = asset
            try:
                raw = (dashboard_root / filename).read_bytes()
            except OSError:
                self._json(503, {"state": "UNAVAILABLE", "reason": "DASHBOARD_ASSET_MISSING"})
                return True
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'",
            )
            self.end_headers()
            self.wfile.write(raw)
            return True

        def do_GET(self) -> None:
            route = urlsplit(self.path)
            if route.path in dashboard_assets:
                if route.query:
                    self._json(400, {"state": "DENY", "reason": "DASHBOARD_QUERY_NOT_SUPPORTED"})
                else:
                    self._dashboard_asset(route.path)
                return
            if not self._authorized():
                self._json(401, {"state": "DENY", "reason": "AUTH_REQUIRED"})
                return
            if route.query and route.path != "/v1/events":
                self._json(400, {"state": "DENY", "reason": "QUERY_NOT_SUPPORTED"})
                return
            try:
                with _WRITE_LOCK:
                    state = self._state()
                    if route.path == "/health":
                        self._json(200, {
                            "state": "READY",
                            "service": "ULPA",
                            "schema": API_VERSION,
                        })
                    elif route.path == "/v1/status":
                        self._json(200, {
                            **state,
                            "runtime_recorder": "IMPLEMENTED_INTERFACE",
                            "provider_adapters": "NOT_CONNECTED",
                            "billing_reconciliation": "NOT_RUN",
                            "signed_scar": "NOT_RUN",
                            "production_certification": "NOT_CERTIFIED",
                            "public_transport": "TLS_INGRESS_REQUIRED",
                            "internal_listener": "LOOPBACK_ONLY",
                        })
                    elif route.path == "/v1/ledger":
                        self._json(200, state)
                    elif route.path == "/v1/comparison":
                        comparison = ledger.verified_model_comparison()
                        self._json(200, {
                            "state": "VERIFIED_RECORDS_ONLY",
                            "verified_invocations": sum(
                                row.get("verified_invocations", 0)
                                for row in comparison.get("models", [])
                            ),
                            "excluded_events": comparison.get("excluded_events", 0),
                            "excluded_by_dimension": comparison.get("excluded_by_dimension", {}),
                            "models": comparison.get("models", []),
                        })
                    elif route.path == "/v1/events":
                        query = parse_qs(route.query, strict_parsing=True)
                        if set(query) - {"limit"} or len(query.get("limit", [])) > 1:
                            self._json(400, {"state": "DENY", "reason": "INVALID_QUERY"})
                            return
                        raw_limit = query.get("limit", ["50"])[0]
                        if not raw_limit.isdigit():
                            self._json(400, {"state": "DENY", "reason": "INVALID_LIMIT"})
                            return
                        limit = min(max(int(raw_limit), 1), 200)
                        entries = list(ledger.iter_entries())[-limit:] if state["ledger_present"] else []
                        self._json(200, {
                            "state": "READ_ONLY",
                            "count": len(entries),
                            "events": [_event_view(entry) for entry in reversed(entries)],
                        })
                    else:
                        self._json(404, {"state": "NOT_FOUND"})
            except ValueError:
                self._json(400, {"state": "DENY", "reason": "INVALID_QUERY"})
            except (LedgerVerificationError, OSError):
                self._json(503, {"state": "QUARANTINE", "reason": "LEDGER_INTEGRITY_UNAVAILABLE"})

        def do_POST(self) -> None:
            if not self._authorized():
                self._json(401, {"state": "DENY", "reason": "AUTH_REQUIRED"})
                return
            if urlsplit(self.path).path != "/v1/invocations" or urlsplit(self.path).query:
                self._json(404, {"state": "NOT_FOUND"})
                return
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > MAX_BODY:
                self._json(413, {"state": "DENY", "reason": "INVALID_OR_OVERSIZED_BODY"})
                return
            try:
                raw = self.rfile.read(int(length))
                payload = json.loads(raw)
                event = AuditEvent.from_mapping(payload)
            except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
                self._json(400, {"state": "DENY", "reason": "INVALID_ULPA_EVENT"})
                return
            if event.evidence_status == EvidenceStatus.VERIFIED:
                self._json(403, {
                    "state": "BLOCKED",
                    "reason": "INDEPENDENT_EVIDENCE_VERIFIER_REQUIRED",
                })
                return
            try:
                with _WRITE_LOCK:
                    state = ledger.verify()
                    if not state.valid:
                        raise LedgerVerificationError("; ".join(state.errors))
                    for prior in ledger.iter_entries():
                        if prior.get("invocation_ref") == event.invocation_ref:
                            self._json(409, {"state": "DENY", "reason": "DUPLICATE_INVOCATION_REF"})
                            return
                    entry = ledger.append(event)
                    self._json(201, {
                        "state": "RECORDED_UNVERIFIED",
                        "invocation_ref": event.invocation_ref,
                        "entry_hash": entry["entry_hash"],
                        "ledger_entries": state.entries + 1,
                    })
            except (LedgerVerificationError, OSError):
                self._json(503, {"state": "QUARANTINE", "reason": "LEDGER_WRITE_UNAVAILABLE"})

        def do_PUT(self) -> None:
            self._json(405, {"state": "DENY", "reason": "METHOD_NOT_ALLOWED"})

        def do_DELETE(self) -> None:
            self._json(405, {"state": "DENY", "reason": "METHOD_NOT_ALLOWED"})

    return ThreadingHTTPServer((_LOOPBACK_HOST, port), Handler)


def main() -> None:
    # OPENAI_PROJECT_KEY belongs exclusively to provider authentication. It is
    # never read here, never used as a bind address, and never logged.
    host = os.environ.get("ULPA_API_HOST", _LOOPBACK_HOST)
    if host != _LOOPBACK_HOST:
        raise SystemExit("ULPA_API_HOST must be 127.0.0.1; expose traffic through TLS ingress")
    raw_port = os.environ.get("ULPA_API_PORT", str(_DEFAULT_PORT))
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise SystemExit("ULPA_API_PORT must be an integer") from exc
    token = os.environ.get("ULPA_API_TOKEN", "")
    path = os.environ.get("ULPA_LEDGER_PATH", "data/ulpa/invocations.jsonl")
    server = create_server(path, token, host=host, port=port)
    print(f"ULPA internal API listening on {host}:{port}; ledger={Path(path).name}; public TLS ingress required")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
