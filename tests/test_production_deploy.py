import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProductionDeploymentContractTests(unittest.TestCase):
    def test_installer_has_valid_bash_syntax(self):
        script = ROOT / "deploy" / "production" / "install.sh"
        result = subprocess.run(
            ["bash", "-n", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_service_is_loopback_9880_behind_tls_443(self):
        api = (ROOT / "src" / "ulpa" / "http_api.py").read_text()
        installer = (ROOT / "deploy" / "production" / "install.sh").read_text()
        unit = (ROOT / "deploy" / "production" / "ulpa.service").read_text()
        self.assertIn('_DEFAULT_PORT = 9880', api)
        self.assertIn('host != _LOOPBACK_HOST', api)
        self.assertIn('listen 443 ssl;', installer)
        self.assertIn('listen 80;', installer)
        self.assertIn('return 308 https://', installer)
        self.assertIn('proxy_pass http://127.0.0.1:9880;', installer)
        self.assertIn('ULPA_API_PORT=9880', installer)
        self.assertIn('User=ulpa', unit)
        self.assertIn('NoNewPrivileges=true', unit)
        self.assertIn('ReadWritePaths=/var/lib/ulpa', unit)

    def test_documentation_does_not_advertise_old_developer_port_as_live(self):
        readme = (ROOT / "README.md").read_text()
        dashboard = (ROOT / "docs" / "DASHBOARD.md").read_text()
        production = (ROOT / "docs" / "PRODUCTION.md").read_text()
        for document in (readme, dashboard, production):
            self.assertNotIn('9896', document)
        self.assertIn('https://<configured-public-hostname>/', production)
        for port in ('9897', '9898', '9899'):
            self.assertIn(port, dashboard)
        self.assertIn('HTTPS on TCP 443', dashboard)


if __name__ == "__main__":
    unittest.main()
