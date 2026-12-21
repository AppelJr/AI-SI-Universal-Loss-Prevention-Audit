import json
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4

from ulpa.http_api import create_server


class ULPAHttpApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.token = "test-token-" + ("x" * 40)
        self.cert = Path(self.tmp.name) / "cert.pem"
        self.key = Path(self.tmp.name) / "key.pem"
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(self.key), "-out", str(self.cert), "-days", "1",
                "-subj", "/CN=localhost",
                "-addext", "subjectAltName=DNS:localhost",
            ],
            check=True, capture_output=True,
        )
        # Trust the generated test CA/certificate; do not disable TLS verification.
        self.tls = ssl.create_default_context(cafile=str(self.cert))
        self.server = create_server(
            Path(self.tmp.name) / "invocations.jsonl",
            self.token,
            host="127.0.0.1",
            port=0,
            tls_cert_file=self.cert,
            tls_key_file=self.key,
            allowed_hosts={"localhost"},
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "https://localhost:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def request(self, path, *, method="GET", body=None, token=None, host=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Host": host} if host is not None else {}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=3, context=self.tls) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def event(self, **overrides):
        value = {
            "event_id": str(uuid4()),
            "observed_at": "2026-12-20T12:00:00Z",
            "invocation_ref": str(uuid4()),
            "question_ref": str(uuid4()),
            "provider": "Local",
            "model": "local-test-model",
            "event_type": "PROVIDER_INVOCATION",
            "invocation_status": "FAIL",
            "evidence_status": "UNVERIFIABLE",
        }
        value.update(overrides)
        return value

    def test_real_tls_handshake_validates_certificate_and_hostname(self):
        status, body = self.request("/health", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "READY")
        self.assertEqual(body["service"], "ULPA")

    def test_host_allowlist_rejects_unlisted_authority(self):
        status, body = self.request("/health", token=self.token, host="attacker.invalid")
        self.assertEqual(status, 421)
        self.assertEqual(body["reason"], "HOST_NOT_ALLOWED")

    def test_dashboard_assets_are_served_without_exposing_api_data(self):
        for path, expected in (
            ("/", "Universal Loss Prevention Audit"),
            ("/dashboard/style.css", "color-scheme:dark"),
            ("/dashboard/app.js", "Authorization:'Bearer '+token"),
        ):
            req = urllib.request.Request(self.base + path)
            with urllib.request.urlopen(req, timeout=3, context=self.tls) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(expected, response.read().decode("utf-8"))
        self.assertEqual(self.request("/v1/status")[0], 401)

    def test_auth_required_and_health(self):
        self.assertEqual(self.request("/health")[0], 401)
        status, body = self.request("/health", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(body["state"], "READY")

    def test_empty_ledger_is_not_reported_as_pass(self):
        status, body = self.request("/v1/status", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(body["integrity"], "NOT_RUN")
        self.assertEqual(body["provider_adapters"], "NOT_CONNECTED")
        self.assertEqual(body["signed_scar"], "NOT_RUN")
        self.assertEqual(body["production_certification"], "NOT_CERTIFIED")
        self.assertEqual(body["public_transport"], "NATIVE_TLS")

    def test_append_then_read_and_verify(self):
        status, body = self.request(
            "/v1/invocations", method="POST", body=self.event(), token=self.token
        )
        self.assertEqual(status, 201)
        self.assertEqual(body["state"], "RECORDED_UNVERIFIED")
        status, ledger = self.request("/v1/ledger", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(ledger["integrity"], "VALID")
        self.assertEqual(ledger["entries"], 1)
        status, events = self.request("/v1/events?limit=20", token=self.token)
        self.assertEqual(status, 200)
        self.assertEqual(events["count"], 1)
        self.assertNotIn("prompt", events["events"][0])

    def test_verified_claim_is_blocked_without_verifier(self):
        status, body = self.request(
            "/v1/invocations", method="POST",
            body=self.event(evidence_status="VERIFIED", evidence_granularity="INVOCATION",
                            measurement_source="provider-export", evidence_ref="opaque-evidence-ref"),
            token=self.token,
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["reason"], "INDEPENDENT_EVIDENCE_VERIFIER_REQUIRED")

    def test_content_and_duplicate_invocation_are_rejected(self):
        status, _ = self.request(
            "/v1/invocations", method="POST",
            body=self.event(prompt="must-not-be-stored"), token=self.token,
        )
        self.assertEqual(status, 400)
        event = self.event()
        self.assertEqual(self.request("/v1/invocations", method="POST", body=event, token=self.token)[0], 201)
        duplicate = dict(event, event_id=str(uuid4()))
        status, body = self.request("/v1/invocations", method="POST", body=duplicate, token=self.token)
        self.assertEqual(status, 409)
        self.assertEqual(body["reason"], "DUPLICATE_INVOCATION_REF")

    def test_api_rejects_invalid_host_token_allowlist_and_port(self):
        for host in ("localhost", ""):
            with self.subTest(host=host), self.assertRaises(ValueError):
                create_server(
                    Path(self.tmp.name) / "x.jsonl", self.token, host=host,
                    tls_cert_file=self.cert, tls_key_file=self.key, allowed_hosts={"localhost"},
                )
        with self.assertRaises(ValueError):
            create_server(
                Path(self.tmp.name) / "x.jsonl", "short",
                tls_cert_file=self.cert, tls_key_file=self.key, allowed_hosts={"localhost"},
            )
        with self.assertRaises(ValueError):
            create_server(
                Path(self.tmp.name) / "x.jsonl", self.token, port=65536,
                tls_cert_file=self.cert, tls_key_file=self.key, allowed_hosts={"localhost"},
            )
        with self.assertRaises(ValueError):
            create_server(
                Path(self.tmp.name) / "x.jsonl", self.token, port=True,
                tls_cert_file=self.cert, tls_key_file=self.key, allowed_hosts={"localhost"},
            )
        for allowlist in (None, set(), {""}, {"https://localhost"}):
            with self.subTest(allowlist=allowlist), self.assertRaises(ValueError):
                create_server(
                    Path(self.tmp.name) / "x.jsonl", self.token,
                    tls_cert_file=self.cert, tls_key_file=self.key, allowed_hosts=allowlist,
                )

    def test_tls_is_mandatory_and_test_server_uses_ephemeral_port(self):
        import inspect
        self.assertEqual(inspect.signature(create_server).parameters["port"].default, 0)
        with self.assertRaisesRegex(ValueError, "TLS_CERTIFICATE_AND_PRIVATE_KEY_REQUIRED"):
            create_server(
                Path(self.tmp.name) / "no-tls.jsonl", self.token, allowed_hosts={"localhost"}
            )


if __name__ == "__main__":
    unittest.main()
