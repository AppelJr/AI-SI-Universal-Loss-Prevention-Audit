import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProductionDeploymentContractTests(unittest.TestCase):
    def test_installer_has_valid_bash_syntax(self):
        result = subprocess.run(
            ["bash", "-n", str(ROOT / "deploy" / "production" / "install.sh")],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_native_tls_binds_network_interface_on_443(self):
        api = (ROOT / "src" / "ulpa" / "http_api.py").read_text()
        installer = (ROOT / "deploy" / "production" / "install.sh").read_text()
        unit = (ROOT / "deploy" / "production" / "ulpa.service").read_text()
        docs = (ROOT / "docs" / "PRODUCTION.md").read_text()
        self.assertIn('_DEFAULT_HOST = "0.0.0.0"', api)
        self.assertIn('_DEFAULT_PORT = 443', api)
        self.assertIn('ssl.TLSVersion.TLSv1_2', api)
        self.assertIn('load_cert_chain', api)
        self.assertIn('wrap_socket', api)
        self.assertIn('ULPA_API_HOST=0.0.0.0', installer)
        self.assertIn('ULPA_API_PORT=443', installer)
        self.assertIn('ULPA_TLS_CERT_FILE=', installer)
        self.assertIn('ULPA_TLS_KEY_FILE=', installer)
        self.assertIn('AmbientCapabilities=CAP_NET_BIND_SERVICE', unit)
        self.assertIn('https://$DOMAIN/health', installer)
        self.assertIn('No Nginx dependency', docs)
        self.assertNotIn('proxy_pass', installer)
        self.assertNotIn('127.0.0.1:9880', installer)
        self.assertNotIn('listen 80;', installer)
        for port in ("9897", "9898", "9899"):
            self.assertIn(port, docs)


if __name__ == "__main__":
    unittest.main()
