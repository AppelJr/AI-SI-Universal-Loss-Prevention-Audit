#!/usr/bin/env python3
"""Read-only provider review using explicit provider API adapters."""
from __future__ import annotations
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PROMPT_PREFIX = (
    "You are an independent code reviewer. Review only the supplied unified diff. "
    "Return actionable findings only, ordered by severity. For each finding include "
    "severity (critical/high/medium/low), file and changed-line reference when possible, "
    "the concrete defect, impact, and minimal remediation. Do not claim tests ran. "
    "If no findings, say so explicitly. This is review-only: do not propose or perform writes.\n\nDIFF:\n"
)
MAX_DIFF_BYTES = 180_000
MAX_RESPONSE_BYTES = 2_000_000

class ReviewError(Exception):
    pass


class ProviderBlockedError(ReviewError):
    pass


def normalize_api_key(value: str) -> str:
    """Accept a raw key or common secret-store formatting without logging it."""
    key = value.strip()
    if key[:7].lower() == "bearer ":
        key = key[7:].strip()
    if len(key) >= 2 and key[0] == key[-1] and key[0] in ("'", '"'):
        key = key[1:-1].strip()
    if not key or any(ch.isspace() for ch in key):
        raise ReviewError("provider credential is empty or contains internal whitespace")
    return key


def _safe_http_error(exc: urllib.error.HTTPError) -> str:
    """Expose provider error codes and request IDs, never response messages or credentials."""
    error_type = "unknown"
    error_code = "unknown"
    try:
        payload = json.loads(exc.read(8192))
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        if isinstance(error, dict):
            for field, target in (("type", "type"), ("code", "code")):
                value = error.get(field)
                if isinstance(value, str) and value and all(ch.isalnum() or ch in "._-" for ch in value):
                    if target == "type":
                        error_type = value[:80]
                    else:
                        error_code = value[:80]
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        pass
    request_id = ""
    if exc.headers:
        request_id = exc.headers.get("x-request-id", "") or exc.headers.get("request-id", "")
    suffix = f"; request_id={request_id[:120]}" if request_id else ""
    return f"provider returned HTTP {exc.code}; error_type={error_type}; error_code={error_code}{suffix}"

class ProviderRequest:
    def __init__(self, url: str, headers: dict[str, str], body: dict[str, Any]):
        self.url = url
        self.headers = headers
        self.body = body

def build_provider_request(provider: str, model: str, key: str, prompt: str) -> ProviderRequest:
    """Map the normalized council request to the provider's documented HTTP contract."""
    key = normalize_api_key(key)
    if provider == "openai":
        return ProviderRequest("https://api.openai.com/v1/responses",
            {"Authorization": f"Bearer {key}"},
            {"model": model, "input": prompt, "store": False})
    if provider == "xai":
        return ProviderRequest("https://api.x.ai/v1/responses",
            {"Authorization": f"Bearer {key}"},
            {"model": model, "input": prompt, "store": False})
    if provider == "anthropic":
        return ProviderRequest("https://api.anthropic.com/v1/messages",
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
            {"model": model, "max_tokens": 2500,
             "messages": [{"role": "user", "content": prompt}]})
    raise ReviewError("unsupported provider")

def request_json(request: ProviderRequest) -> tuple[dict[str, Any], dict[str, str]]:
    data = json.dumps(request.body, separators=(",", ":")).encode()
    req = urllib.request.Request(request.url, data=data,
        headers={**request.headers, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ReviewError("provider response exceeded the configured size ceiling")
            if response.status < 200 or response.status >= 300:
                raise ReviewError(f"provider returned HTTP {response.status}")
            response_headers = {k.lower(): v for k, v in response.headers.items()}
    except urllib.error.HTTPError as exc:
        detail = _safe_http_error(exc)
        if "error_code=ip_not_authorized" in detail:
            raise ProviderBlockedError(detail) from None
        raise ReviewError(detail) from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ReviewError(f"provider transport failure: {type(exc).__name__}") from None
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ReviewError("provider returned invalid JSON") from None
    if not isinstance(parsed, dict):
        raise ReviewError("provider response was not a JSON object")
    return parsed, response_headers

def extract(provider: str, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    usage = payload.get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    if provider in ("openai", "xai"):
        status = payload.get("status")
        if status is not None and status != "completed":
            raise ReviewError(f"provider response did not complete (status={status})")
        parts = []
        for item in payload.get("output", []):
            if not isinstance(item, dict):
                continue
            for content in item.get("content", []):
                if isinstance(content, dict) and content.get("type") in ("output_text", "text"):
                    value = content.get("text")
                    if isinstance(value, str):
                        parts.append(value)
        return "\n".join(parts), usage
    if provider == "anthropic":
        parts = []
        for block in payload.get("content", []):
            if isinstance(block, dict) and block.get("type") == "text":
                value = block.get("text")
                if isinstance(value, str):
                    parts.append(value)
        return "\n".join(parts), usage
    raise ReviewError("unsupported provider")

def numeric_count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None

def main() -> int:
    provider = os.environ.get("REVIEW_PROVIDER", "")
    model = os.environ.get("REVIEW_MODEL", "")
    key = os.environ.get("REVIEW_API_KEY", "")
    summary = Path(os.environ.get("GITHUB_STEP_SUMMARY", "/dev/null"))
    output = Path(os.environ.get("GITHUB_OUTPUT", "/dev/null"))

    def finish(status: str, message: str, code: int) -> int:
        with output.open("a", encoding="utf-8") as f:
            f.write(f"status={status}\n")
        with summary.open("a", encoding="utf-8") as f:
            f.write(f"## {provider or 'Provider'} review: **{status}**\n\n{message}\n")
        print(f"{status}: {message}")
        return code

    if provider not in ("openai", "anthropic", "xai"):
        return finish("FAIL", "Unsupported provider configuration.", 1)
    is_fork = os.environ.get("PR_IS_FORK", "").lower() == "true"
    trusted_context = os.environ.get("ULPA_TRUSTED_REVIEW_CONTEXT", "")
    if is_fork and trusted_context != "workflow_run":
        return finish("BLOCKED", "Fork PR provider calls require the trusted workflow_run execution boundary.", 78)
    if not key:
        return finish("BLOCKED", "Required provider secret is unavailable to this trusted job; verify the exact repository Actions secret name and scope.", 78)
    if not model:
        return finish("BLOCKED", "Required repository model variable is not configured.", 78)
    diff_path = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "ulpa-pr-review.diff"
    if not diff_path.is_file():
        return finish("FAIL", "Bounded diff file is missing.", 1)
    try:
        diff_bytes = diff_path.read_bytes()
        if not diff_bytes or len(diff_bytes) > MAX_DIFF_BYTES:
            return finish("BLOCKED", "Diff is empty or exceeds the configured size ceiling.", 78)
        diff = diff_bytes.decode("utf-8", "strict")
    except (OSError, UnicodeDecodeError):
        return finish("FAIL", "Bounded diff could not be read as UTF-8.", 1)
    try:
        request = build_provider_request(provider, model, key, PROMPT_PREFIX + diff)
        payload, response_headers = request_json(request)
        findings, usage = extract(provider, payload)
        if not findings.strip():
            raise ReviewError("provider response contained no review text")
        input_tokens = numeric_count(usage.get("input_tokens", usage.get("prompt_tokens")))
        output_tokens = numeric_count(usage.get("output_tokens", usage.get("completion_tokens")))
        usage_status = "VERIFIED" if input_tokens is not None and output_tokens is not None else "UNVERIFIABLE"
        usage_line = (f"Usage evidence: {usage_status}; input tokens: {input_tokens if input_tokens is not None else 'UNKNOWN'}; "
            f"output tokens: {output_tokens if output_tokens is not None else 'UNKNOWN'}; billed cost: NOT_RETURNED_BY_THIS_RESPONSE")
        ticks = usage.get("cost_in_usd_ticks")
        if provider == "xai" and isinstance(ticks, int) and not isinstance(ticks, bool):
            usage_line += f"; xAI cost_in_usd_ticks: {ticks} (raw provider unit; no currency conversion applied)"
        request_id = response_headers.get("x-request-id") or response_headers.get("request-id")
        if request_id:
            usage_line += f"; provider_request_id: {request_id[:200]}"
        return finish("PASS", usage_line + "\n\n### Findings\n\n" + findings, 0)
    except ProviderBlockedError as exc:
        return finish("BLOCKED", str(exc), 78)
    except ReviewError as exc:
        return finish("FAIL", str(exc), 1)

if __name__ == "__main__":
    raise SystemExit(main())
