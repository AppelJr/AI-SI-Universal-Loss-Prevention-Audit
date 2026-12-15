#!/usr/bin/env python3
"""One-call OpenAI live probe. Metadata only; no prompt/response persistence."""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ulpa.contracts import (
    AuditEvent,
    EvidenceGranularity,
    EvidenceStatus,
    InvocationStatus,
)
from ulpa.ledger import HashChainLedger


def emit(value: dict) -> None:
    print(json.dumps(value, sort_keys=True, separators=(",", ":")))


def stop(status: str, reason: str, code: int, **extra: object) -> None:
    emit({"status": status, "reason": reason, **extra})
    raise SystemExit(code)


def main() -> None:
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        stop("BLOCKED", "OPENAI_API_KEY secret is not available to this workflow", 78)

    requested_model = os.environ.get("ULPA_OPENAI_MODEL", "gpt-4.1-mini")
    invocation_ref = str(uuid4())
    question_ref = str(uuid4())
    started_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    # This minimal probe input is transient. It is never written to the ledger,
    # artifact, stdout, stderr, or GitHub Actions outputs.
    payload = {
        "model": requested_model,
        "input": "Return exactly: ULPA-LIVE-OK",
        "store": False,
        "temperature": 0.0,
        "max_output_tokens": 16,
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            status_code = response.status
            request_id = response.headers.get("x-request-id")
            response_data = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        stop(
            "FAIL",
            "OpenAI API rejected the live probe",
            1,
            http_status=exc.code,
            provider_request_id=exc.headers.get("x-request-id"),
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        stop("FAIL", "OpenAI API transport failed", 1, error_class=type(exc).__name__)
    except (json.JSONDecodeError, UnicodeDecodeError):
        stop("FAIL", "OpenAI API returned an invalid JSON response", 1)

    response_id = response_data.get("id")
    exact_model = response_data.get("model")
    usage = response_data.get("usage")
    input_tokens = usage.get("input_tokens") if isinstance(usage, dict) else None
    output_tokens = usage.get("output_tokens") if isinstance(usage, dict) else None

    if (
        status_code != 200
        or response_data.get("status") != "completed"
        or not isinstance(response_id, str)
        or not response_id
        or not isinstance(request_id, str)
        or not request_id
        or not isinstance(exact_model, str)
        or not exact_model
        or isinstance(input_tokens, bool)
        or not isinstance(input_tokens, int)
        or input_tokens < 0
        or isinstance(output_tokens, bool)
        or not isinstance(output_tokens, int)
        or output_tokens < 0
    ):
        stop(
            "UNVERIFIABLE",
            "Provider response did not contain the required invocation metadata",
            2,
            http_status=status_code,
            provider_request_id=request_id,
        )

    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    event = AuditEvent(
        event_id=str(uuid4()),
        observed_at=observed_at,
        invocation_ref=invocation_ref,
        question_ref=question_ref,
        provider="openai",
        model=exact_model,
        event_type="PROVIDER_INVOCATION",
        invocation_status=InvocationStatus.PASS,
        evidence_status=EvidenceStatus.PENDING,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        measurement_source="OPENAI_RESPONSES_API_USAGE",
        evidence_ref=response_id,
        evidence_granularity=EvidenceGranularity.INVOCATION,
    )

    out_dir = Path("ulpa-live-artifacts")
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    ledger = HashChainLedger(out_dir / "openai-live.jsonl")
    entry = ledger.append(event)
    verification = ledger.verify()
    if not verification.valid or verification.entries != 1:
        stop("FAIL", "Local ULPA hash-chain verification failed", 3)

    # The response text and original request body are intentionally omitted.
    result = {
        "schema": "ulpa.openai-live-probe/1.0",
        "status": "PASS",
        "provider": "openai",
        "provider_endpoint": "https://api.openai.com/v1/responses",
        "http_status": status_code,
        "provider_request_id": request_id,
        "provider_response_id": response_id,
        "requested_model": requested_model,
        "returned_model": exact_model,
        "temperature": 0.0,
        "invocation_ref": invocation_ref,
        "question_ref": question_ref,
        "started_at_utc": started_at,
        "observed_at_utc": observed_at,
        "provider_reported_usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        },
        "usage_evidence_status": "PENDING_INDEPENDENT_RECONCILIATION",
        "billed_cost": None,
        "billing_status": "NOT_RUN",
        "scar_signature_status": "NOT_RUN",
        "ledger_integrity": {
            "status": "PASS",
            "entries": verification.entries,
            "head_hash": verification.head_hash,
            "entry_hash": entry["entry_hash"],
        },
        "content_retained": False,
    }
    (out_dir / "openai-live-result.json").write_text(
        json.dumps(result, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    emit(result)


if __name__ == "__main__":
    main()
