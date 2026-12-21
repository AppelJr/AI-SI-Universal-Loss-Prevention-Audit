"""Authenticated ULPA API with mandatory native TLS and hostname enforcement.

Production entry point binds the configured non-loopback network interface on
TCP 443/9443. Test callers may use an ephemeral port, but must still provide
a certificate, private key, and explicit Host allowlist.
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import os
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .contracts import AuditEvent, EvidenceStatus
from .ledger import HashChainLedger, LedgerVerificationError

MAX_BODY = 64 * 1024
API_VERSION = "ulpa-http/1.3"
_WRITE_LOCK = threading.RLock()
_DEFAULT_HOST = "0.0.0.0"
_DEFAULT_PORT = 443


def _event_view(entry: dict[str, Any]) -> dict[str, Any]:
    """Return only canonical ULPA fields plus hash-chain linkage."""
    allowed = set(AuditEvent.__dataclass_fields__) | {"prev_hash", "entry_hash"}
    return {key: value for key, value in entry.items() if key in allowed}


def _normalize_allowed_hosts(values: set[str] | None) -> frozenset[str]:
    if not values:
        raise ValueError("ULPA_ALLOWED_HOSTS_REQUIRED")
    normalized: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError("ULPA_ALLOWED_HOST_INVALID")
        parsed = urlsplit("//" + value)
        if not parsed.hostname or parsed.port is not None or parsed.username or parsed.password:
            raise ValueError("ULPA_ALLOWED_HOST_INVALID")
        if parsed.hostname != value or any(ch in value for ch in "/?#@"):
            raise ValueError("ULPA_ALLOWED_HOST_INVALID")
        normalized.add(parsed.hostname.lower().rstrip("."))
    if not normalized:
        raise ValueError("ULPA_ALLOWED_HOSTS_REQUIRED")
    return frozenset(normalized)


def create_server(
    ledger_path: str | os.PathLike[str],
    token: str,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    tls_cert_file: str | os.PathLike[str] | None = None,
    tls_key_file: str | os.PathLike[str] | None = None,
    allowed_hosts: set[str] | None = None,
) -> ThreadingHTTPServer:
    if not isinstance(host, str) or not host or host == "localhost":
        raise ValueError("ULPA_API_HOST_INVALID")
    if isinstance(port, bool) or not isinstance(port, int) or (port != 0 and not 1 <= port <= 65535):
        raise ValueError("ULPA_API_PORT_OUT_OF_RANGE")
    if not isinstance(token, str) or len(token.encode("utf-8")) < 32:
        raise ValueError("ULPA_API_TOKEN_MUST_BE_AT_LEAST_32_BYTES")
    if not tls_cert_file or not tls_key_file:
        raise ValueError("ULPA_TLS_CERTIFICATE_AND_PRIVATE_KEY_REQUIRED")
    if not Path(tls_cert_file).is_file() or not Path(tls_key_file).is_file():
        raise ValueError("ULPA_TLS_CERTIFICATE_OR_PRIVATE_KEY_MISSING")
    host_allowlist = _normalize_allowed_hosts(allowed_hosts)
    tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls_context.minimum_version = ssl.TLSVersion.TLSv1_2
    tls_context.options |= ssl.OP_NO_COMPRESSION
    tls_context.load_cert_chain(certfile=str(tls_cert_file), keyfile=str(tls_key_file))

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
        server_version = "ULPA/1.3"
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
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.end_headers()
            self.wfile.write(raw)

        def _host_allowed(self) -> bool:
            raw_host = self.headers.get("Host", "")
            try:
                parsed = urlsplit("//" + raw_host)
                hostname = parsed.hostname
                # A Host header must contain exactly one host and optional port.
                if not hostname or parsed.username or parsed.password:
                    return False
                if parsed.path or parsed.query or parsed.fragment:
                    return False
                return hostname.lower().rstrip(".") in host_allowlist
            except ValueError:
                return False

        def _request_gate(self) -> bool:
            if not self._host_allowed():
                self._json(421, {"state": "DENY", "reason": "HOST_NOT_ALLOWED"})
                return False
            return True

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
            self.send_header("Strict-Transport-Security", "max-age=31536000")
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
            if not self._request_gate():
                return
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
                            "public_transport": "NATIVE_TLS",
                            "listener_scope": "CONFIGURED_NETWORK_INTERFACE",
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
            if not self._request_gate():
                return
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

    server = ThreadingHTTPServer((host, port), Handler)
    try:
        server.socket = tls_context.wrap_socket(server.socket, server_side=True)
    except BaseException:
        server.server_close()
        raise
    return server


def main() -> None:
    host = os.environ.get("ULPA_API_HOST", _DEFAULT_HOST)
    raw_port = os.environ.get("ULPA_API_PORT", str(_DEFAULT_PORT))
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise SystemExit("ULPA_API_PORT must be an integer") from exc
    if port not in {443, 9443}:
        raise SystemExit("Production ULPA requires TCP 443 or explicitly configured 9443")
    try:
        parsed_host = ipaddress.ip_address(host)
    except ValueError as exc:
        raise SystemExit("ULPA_API_HOST must be a literal assigned interface IP") from exc
    if parsed_host.version != 4 or parsed_host.is_loopback or parsed_host.is_multicast or (parsed_host.is_reserved and not parsed_host.is_unspecified):
        raise SystemExit("Production ULPA requires a non-loopback IPv4 unicast interface")
    token = os.environ.get("ULPA_API_TOKEN", "")
    path = os.environ.get("ULPA_LEDGER_PATH", "/var/lib/ulpa/invocations.jsonl")
    cert = os.environ.get("ULPA_TLS_CERT_FILE", "")
    key = os.environ.get("ULPA_TLS_KEY_FILE", "")
    allowed = {item.strip().lower() for item in os.environ.get("ULPA_ALLOWED_HOSTS", "").split(",") if item.strip()}
    if not allowed:
        raise SystemExit("ULPA_ALLOWED_HOSTS must contain the production DNS name(s)")
    server = create_server(path, token, host=host, port=port, tls_cert_file=cert, tls_key_file=key, allowed_hosts=allowed)
    print(f"ULPA native TLS listener active on {host}:{port}; ledger={Path(path).name}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
