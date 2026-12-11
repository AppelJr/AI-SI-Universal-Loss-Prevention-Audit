from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from ulpa.contracts import AuditEvent, EvidenceGranularity
from ulpa.ledger import HashChainLedger


ROOT = Path(__file__).resolve().parents[1]


def verified_event():
    return AuditEvent.from_mapping({
        "event_id": str(uuid4()),
        "observed_at": "2026-12-11T12:00:00Z",
        "invocation_ref": "inv_" + "a" * 32,
        "question_ref": "qst_" + "b" * 32,
        "provider": "provider.example",
        "model": "exact-model-v1",
        "event_type": "PROVIDER_INVOCATION",
        "invocation_status": "PASS",
        "evidence_status": "VERIFIED",
        "evidence_granularity": EvidenceGranularity.INVOCATION.value,
        "measurement_source": "provider_usage_export",
        "evidence_ref": "evidence_" + "c" * 32,
        "input_tokens": 10,
        "output_tokens": 20,
    })


class ScarCliTests(unittest.TestCase):
    def run_verifier(self, path: Path) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "verify_scar.py"), "--ledger", str(path)],
            cwd=ROOT,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )

    def test_missing_ledger_is_not_claimed_as_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_verifier(Path(directory) / "missing.jsonl")
        self.assertEqual(result.returncode, 0)
        self.assertIn("SCAR_ATTESTATION=NOT_RUN", result.stdout)

    def test_valid_ledger_reports_verified_record_count(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scar.jsonl"
            HashChainLedger(path).append(verified_event())
            result = self.run_verifier(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SCAR_CHAIN=PASS entries=1", result.stdout)
        self.assertIn("SCAR_VERIFIED_INVOCATIONS=1", result.stdout)

    def test_tampered_ledger_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scar.jsonl"
            HashChainLedger(path).append(verified_event())
            record = json.loads(path.read_text(encoding="utf-8"))
            record["model"] = "tampered-model"
            path.write_text(json.dumps(record) + "\n", encoding="utf-8")
            result = self.run_verifier(path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("SCAR_CHAIN=FAIL", result.stderr)


if __name__ == "__main__":
    unittest.main()
