#!/usr/bin/env python3
"""Read-only provider review. Never posts comments or stores raw API payloads."""
from __future__ import annotations
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

PROMPT_PREFIX = (
    "You are an independent code reviewer. Review only the supplied unified diff. "
    "Return actionable findings only, ordered by severity. For each finding include "
    "severity (critical/high/medium/low), file and changed-line reference when possible, "
    "the concrete defect, impact, and minimal remediation. Do not claim tests ran. "
    "If no findings, say so explicitly. This is review-only: do not propose or perform writes.\n\nDIFF:\n"
)

class ReviewError(Exception):
    pass

def request_json(url: str, headers: dict[str, str], body: dict) -> dict:
    data = json.dumps(body, separators=(",", ":")).encode()
    req = urllib.request.Request(url, data=data, headers={**headers, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read(2_000_000)
            if response.status < 200 or response.status >= 300:
                raise ReviewError(f"provider returned HTTP {response.status}")
    except urllib.error.HTTPError as exc:
        raise ReviewError(f"provider returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ReviewError(f"provider transport failure: {type(exc).__name__}") from None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        raise ReviewError("provider returned invalid JSON") from None
    if not isinstance(parsed, dict):
        raise ReviewError("provider response was not a JSON object")
    return parsed

def extract(provider: str, payload: dict) -> tuple[str, dict]:
    usage = payload.get("usage") or {}
    if provider in ("openai", "xai"):
        parts = []
        for item in payload.get("output", []):
            for content in item.get("content", []) if isinstance(item, dict) else []:
                if isinstance(content, dict) and content.get("type") in ("output_text", "text"):
                    parts.append(content.get("text", ""))
        return "\n".join(x for x in parts if x), usage
    if provider == "anthropic":
        return "\n".join(b.get("text", "") for b in payload.get("content", []) if isinstance(b, dict) and b.get("type") == "text"), usage
    raise ReviewError("unsupported provider")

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
    if os.environ.get("PR_IS_FORK", "").lower() == "true":
        return finish("BLOCKED", "Fork PR provider calls are disabled by policy.", 78)
    if not key:
        return finish("BLOCKED", "Required provider secret is unavailable (fork PRs do not receive repository secrets).", 78)
    if not model:
        return finish("BLOCKED", "Required repository variable REVIEW_MODEL is not configured.", 78)
    diff_path = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "ulpa-pr-review.diff"
    if not diff_path.is_file():
        return finish("FAIL", "Bounded diff file is missing.", 1)
    diff = diff_path.read_text(encoding="utf-8", errors="strict")
    if not diff or len(diff.encode()) > 180_000:
        return finish("BLOCKED", "Diff is empty or exceeds the configured size ceiling.", 78)
    prompt = PROMPT_PREFIX + diff
    try:
        if provider == "openai":
            payload = request_json("https://api.openai.com/v1/responses", {"Authorization": f"Bearer {key}"}, {"model": model, "input": prompt, "store": False})
        elif provider == "xai":
            payload = request_json("https://api.x.ai/v1/responses", {"Authorization": f"Bearer {key}"}, {"model": model, "input": prompt, "store": False})
        else:
            payload = request_json("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, {"model": model, "max_tokens": 2500, "messages": [{"role": "user", "content": prompt}]})
        findings, usage = extract(provider, payload)
        if not findings.strip():
            raise ReviewError("provider response contained no review text")
        input_tokens = usage.get("input_tokens", usage.get("prompt_tokens"))
        output_tokens = usage.get("output_tokens", usage.get("completion_tokens"))
        numeric = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
        input_tokens, output_tokens = numeric(input_tokens), numeric(output_tokens)
        usage_status = "VERIFIED" if input_tokens is not None and output_tokens is not None else "UNVERIFIABLE"
        usage_line = f"Usage evidence: {usage_status}; input tokens: {input_tokens if input_tokens is not None else 'UNKNOWN'}; output tokens: {output_tokens if output_tokens is not None else 'UNKNOWN'}; billed cost: NOT_RETURNED_BY_THIS_RESPONSE"
        if provider == "xai" and isinstance(usage.get("cost_in_usd_ticks"), int):
            usage_line += f"; xAI cost_in_usd_ticks: {usage['cost_in_usd_ticks']} (raw provider unit; no currency conversion applied)"
        return finish("PASS", usage_line + "\n\n### Findings\n\n" + findings, 0)
    except ReviewError as exc:
        return finish("FAIL", str(exc), 1)

if __name__ == "__main__":
    raise SystemExit(main())
