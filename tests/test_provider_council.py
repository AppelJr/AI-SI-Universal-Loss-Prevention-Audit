from __future__ import annotations
import importlib.util
import io
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

ROOT = Path(__file__).resolve().parents[1]

def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module

review = load("provider_review", ROOT / "scripts/reviewers/provider_review.py")
prepare = load("prepare_diff", ROOT / "scripts/reviewers/prepare_diff.py")
duck = load("duck_research", ROOT / "scripts/reviewers/duck_research.py")

class ProviderAdapterTests(unittest.TestCase):
    def test_openai_uses_responses_contract(self):
        request = review.build_provider_request("openai", "model-test", "secret", "review")
        self.assertEqual(request.url, "https://api.openai.com/v1/responses")
        self.assertEqual(request.headers["Authorization"], "Bearer secret")
        self.assertEqual(request.body, {"model": "model-test", "input": "review", "store": False})

    def test_xai_uses_responses_contract(self):
        request = review.build_provider_request("xai", "model-test", "secret", "review")
        self.assertEqual(request.url, "https://api.x.ai/v1/responses")
        self.assertEqual(request.headers["Authorization"], "Bearer secret")
        self.assertEqual(request.body, {"model": "model-test", "input": "review", "store": False})

    def test_anthropic_uses_native_messages_contract(self):
        request = review.build_provider_request("anthropic", "model-test", "secret", "review")
        self.assertEqual(request.url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(request.headers["x-api-key"], "secret")
        self.assertEqual(request.headers["anthropic-version"], "2023-06-01")
        self.assertEqual(request.body["messages"], [{"role": "user", "content": "review"}])

    def test_openai_key_normalization_accepts_raw_and_bearer_values(self):
        self.assertEqual(review.normalize_api_key("sk-proj-example"), "sk-proj-example")
        self.assertEqual(review.normalize_api_key("  Bearer sk-proj-example  "), "sk-proj-example")
        self.assertEqual(review.normalize_api_key('"sk-proj-example"'), "sk-proj-example")

    def test_openai_key_normalization_rejects_internal_whitespace(self):
        with self.assertRaisesRegex(review.ReviewError, "internal whitespace"):
            review.normalize_api_key("sk-proj-example invalid")

    def test_ip_allowlist_denial_is_blocked_and_sanitized(self):
        body = b'{"error":{"type":"invalid_request_error","code":"ip_not_authorized","message":"IP is not authorized"}}'
        error = review.urllib.error.HTTPError(
            "https://api.openai.com/v1/responses", 401, "Unauthorized",
            {"x-request-id": "req_test_safe"}, io.BytesIO(body)
        )
        request = review.build_provider_request("openai", "model-test", "secret", "review")
        with patch.object(review.urllib.request, "urlopen", side_effect=error):
            with self.assertRaises(review.ProviderBlockedError) as caught:
                review.request_json(request)
        self.assertIn("error_code=ip_not_authorized", str(caught.exception))
        self.assertIn("request_id=req_test_safe", str(caught.exception))
        self.assertNotIn("IP is not authorized", str(caught.exception))
        self.assertNotIn("secret", str(caught.exception))

    def test_unknown_provider_rejected(self):
        with self.assertRaises(review.ReviewError):
            review.build_provider_request("duck", "model", "key", "prompt")

    def test_openai_and_xai_response_text_usage(self):
        payload = {"status": "completed", "output": [{"content": [{"type": "output_text", "text": "HIGH: defect"}]}],
                   "usage": {"input_tokens": 120, "output_tokens": 30}}
        for provider in ("openai", "xai"):
            text, usage = review.extract(provider, payload)
            self.assertEqual(text, "HIGH: defect")
            self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (120, 30))

    def test_incomplete_response_is_not_pass(self):
        with self.assertRaises(review.ReviewError):
            review.extract("openai", {"status": "incomplete", "output": [], "usage": {}})

    def test_anthropic_messages_text_and_usage(self):
        text, usage = review.extract("anthropic", {"content": [{"type": "text", "text": "MEDIUM: issue"}],
                                                    "usage": {"input_tokens": 50, "output_tokens": 12}})
        self.assertEqual(text, "MEDIUM: issue")
        self.assertEqual((usage["input_tokens"], usage["output_tokens"]), (50, 12))

class ProviderExecutionGuardTests(unittest.TestCase):
    def test_fork_review_is_blocked_before_provider_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ulpa-pr-review.diff").write_text("diff --git a/a.py b/a.py\n", encoding="utf-8")
            output, summary = root / "output", root / "summary"
            env = {"REVIEW_PROVIDER": "openai", "REVIEW_MODEL": "model-test",
                   "REVIEW_API_KEY": "not-a-real-key", "PR_IS_FORK": "true",
                   "RUNNER_TEMP": tmp, "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}
            with patch.dict(os.environ, env, clear=False):
                self.assertEqual(review.main(), 78)
            self.assertIn("status=BLOCKED", output.read_text())
            self.assertIn("require the trusted workflow_run execution boundary", summary.read_text())


    def test_fork_review_runs_only_in_trusted_workflow_run_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ulpa-pr-review.diff").write_text("diff --git a/a.py b/a.py\\n", encoding="utf-8")
            output, summary = root / "output", root / "summary"
            env = {"REVIEW_PROVIDER": "openai", "REVIEW_MODEL": "model-test",
                   "REVIEW_API_KEY": "not-a-real-key", "PR_IS_FORK": "true",
                   "ULPA_TRUSTED_REVIEW_CONTEXT": "workflow_run",
                   "RUNNER_TEMP": tmp, "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}
            payload = {"status": "completed", "output": [{"content": [{"type": "output_text", "text": "No findings."}]}],
                       "usage": {"input_tokens": 10, "output_tokens": 5}}
            with patch.dict(os.environ, env, clear=False), patch.object(review, "request_json", return_value=(payload, {})) as request:
                self.assertEqual(review.main(), 0)
            request.assert_called_once()
            self.assertIn("status=PASS", output.read_text())

class DuckResearchTests(unittest.TestCase):
    def test_queries_use_dependency_identifiers_not_source_hunks(self):
        diff = """diff --git a/requirements.txt b/requirements.txt
+++ b/requirements.txt
+requests==2.32.0
+cryptography>=44.0
diff --git a/src/auth.py b/src/auth.py
+++ b/src/auth.py
+subprocess.run(command, shell=True)
"""
        queries = duck.queries_from_diff(diff)
        self.assertTrue(any("requests" in q for q in queries))
        self.assertTrue(any("cryptography" in q for q in queries))
        self.assertTrue(any("command injection" in q for q in queries))
        self.assertFalse(any("subprocess.run" in q for q in queries))

    def test_duck_redirect_unwrap_and_reject_internal_url(self):
        wrapped = "https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fadvisory"
        self.assertEqual(duck.unwrap_url(wrapped), "https://example.com/advisory")
        self.assertEqual(duck.unwrap_url("https://duckduckgo.com/about"), "")

    def test_html_result_parser_extracts_title_and_link(self):
        html = '<a class="result__a" href="https://example.com/security">Advisory</a><div class="result__snippet">Patch release details</div>'
        parser = duck.ResultParser()
        parser.feed(html)
        self.assertEqual(parser.results[0]["title"], "Advisory")
        self.assertEqual(parser.results[0]["url"], "https://example.com/security")
        self.assertIn("Patch release details", parser.results[0].get("snippet", ""))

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

class WorkflowWiringTests(unittest.TestCase):
    def test_unprivileged_signal_contains_no_privileged_work(self):
        signal = (ROOT / ".github/workflows/provider-council.yml").read_text(encoding="utf-8")
        self.assertEqual(signal.count("${{"), signal.count("}}"))
        self.assertNotIn("pull_request_target", signal)
        self.assertNotIn("secrets.", signal)
        self.assertNotIn("provider_review.py", signal)
        self.assertIn("pull_request:", signal)
        self.assertIn("PR_HEAD_SHA: ${{ github.event.pull_request.head.sha }}", signal)

    def test_trusted_council_uses_workflow_run_context(self):
        content = (ROOT / ".github/workflows/provider-council-trusted.yml").read_text(encoding="utf-8")
        self.assertEqual(content.count("${{"), content.count("}}"))
        self.assertNotIn("pull_request_target", content)
        self.assertIn("workflow_run:", content)
        self.assertIn("status: ${{ steps.research.outputs.status", content)
        self.assertIn("GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}", content)
        self.assertIn("PR_BASE_SHA: ${{ github.event.workflow_run.pull_requests[0].base.sha }}", content)
        self.assertIn("PR_NUMBER: ${{ github.event.workflow_run.pull_requests[0].number }}", content)
        self.assertIn("OPENAI_RUNNER_LABELS", content)
        self.assertIn("ULPA_TRUSTED_REVIEW_CONTEXT: workflow_run", content)\n        self.assertIn("REVIEW_API_KEY: ${{ secrets.OPENAI_PROJ_KEY }}", content)\n        self.assertIn("REVIEW_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}", content)\n        self.assertIn("REVIEW_API_KEY: ${{ secrets.XAI_API_KEY }}", content)\n        self.assertNotIn("head_repository.full_name == github.repository && secrets.", content)

if __name__ == "__main__":
    unittest.main()
