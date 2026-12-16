from __future__ import annotations
import importlib.util
import os
import tempfile
from unittest.mock import patch
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module

review = load("provider_review", ROOT / "scripts/reviewers/provider_review.py")
prepare = load("prepare_diff", ROOT / "scripts/reviewers/prepare_diff.py")

class ProviderResponseParsingTests(unittest.TestCase):
    def test_openai_responses_text_and_usage(self):
        text, usage = review.extract("openai", {"output": [{"content": [{"type": "output_text", "text": "HIGH: bug"}]}], "usage": {"input_tokens": 120, "output_tokens": 30}})
        self.assertEqual(text, "HIGH: bug")
        self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (120, 30))

    def test_xai_response_text_and_raw_cost_ticks(self):
        text, usage = review.extract("xai", {"output": [{"content": [{"type": "output_text", "text": "No findings."}]}], "usage": {"input_tokens": 10, "output_tokens": 4, "cost_in_usd_ticks": 1000}})
        self.assertEqual(text, "No findings.")
        self.assertEqual(usage["cost_in_usd_ticks"], 1000)

    def test_anthropic_messages_text_and_usage(self):
        text, usage = review.extract("anthropic", {"content": [{"type": "text", "text": "MEDIUM: issue"}], "usage": {"input_tokens": 50, "output_tokens": 12}})
        self.assertEqual(text, "MEDIUM: issue")
        self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (50, 12))

    def test_unknown_provider_rejected(self):
        with self.assertRaises(review.ReviewError):
            review.extract("duck", {})

    def test_fork_review_is_blocked_before_provider_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ulpa-pr-review.diff").write_text("diff --git a/a.py b/a.py\\n", encoding="utf-8")
            output = root / "output"
            summary = root / "summary"
            env = {
                "REVIEW_PROVIDER": "openai",
                "REVIEW_MODEL": "model-test",
                "REVIEW_API_KEY": "not-a-real-key",
                "PR_IS_FORK": "true",
                "RUNNER_TEMP": tmp,
                "GITHUB_OUTPUT": str(output),
                "GITHUB_STEP_SUMMARY": str(summary),
            }
            with patch.dict(os.environ, env, clear=False):
                self.assertEqual(review.main(), 78)
            self.assertIn("status=BLOCKED", output.read_text())
            self.assertIn("Fork PR provider calls are disabled", summary.read_text())

class DiffSafetyTests(unittest.TestCase):
    def test_private_key_is_detected(self):
        sample = b"-----BEGIN OPENSSH PRIVATE KEY-----\nredacted\n"
        self.assertTrue(any(p.search(sample) for p in prepare.SECRET_PATTERNS))

    def test_github_token_is_detected(self):
        sample = b"ghp_" + b"A" * 36
        self.assertTrue(any(p.search(sample) for p in prepare.SECRET_PATTERNS))

    def test_openai_project_key_is_detected(self):
        sample = b"sk-proj-" + b"A" * 32
        self.assertTrue(any(p.search(sample) for p in prepare.SECRET_PATTERNS))

if __name__ == "__main__":
    unittest.main()
