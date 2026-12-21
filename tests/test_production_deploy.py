import os
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProductionRuntimeGateTests(unittest.TestCase):
    def run_entrypoint(self, *, host, port):
        env = os.environ.copy()
        env.update({
            "ULPA_API_HOST": host,
            "ULPA_API_PORT": str(port),
            "ULPA_API_TOKEN": "runtime-test-token-" + ("x" * 40),
            "ULPA_ALLOWED_HOSTS": "ulpa.example.invalid",
            "ULPA_TLS_CERT_FILE": str(ROOT / "missing-test-cert.pem"),
            "ULPA_TLS_KEY_FILE": str(ROOT / "missing-test-key.pem"),
            "ULPA_LEDGER_PATH": str(ROOT / "runtime-test-ledger.jsonl"),
            "PYTHONPATH": str(ROOT / "src"),
        })
        return subprocess.run(
            [sys.executable, "-m", "ulpa.http_api"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=5,
        )

    def test_production_entrypoint_rejects_loopback_bind(self):
        result = self.run_entrypoint(host="127.0.0.1", port=443)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("non-loopback IPv4", result.stderr)

    def test_production_entrypoint_rejects_nonproduction_port(self):
        result = self.run_entrypoint(host="0.0.0.0", port=9880)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("TCP 443 or explicitly configured 9443", result.stderr)

    def test_production_entrypoint_rejects_hostname_bind_alias(self):
        result = self.run_entrypoint(host="localhost", port=443)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("literal assigned interface IP", result.stderr)

    def test_production_entrypoint_rejects_multicast_bind(self):
        result = self.run_entrypoint(host="224.0.0.1", port=443)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("non-loopback IPv4", result.stderr)

    def test_installer_shell_parser_executes(self):
        result = subprocess.run(
            ["bash", "-n", str(ROOT / "deploy" / "production" / "install.sh")],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
