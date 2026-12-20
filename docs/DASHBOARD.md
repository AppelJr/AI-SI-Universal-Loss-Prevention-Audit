# ULPA local dashboard

The dashboard is part of this repository and is served by the canonical ULPA Python API. It is a read-only projection of the same ledger used by `HashChainLedger` and `ProviderInvocationRecorder`.

## Run

Requirements: Python 3.11+, no runtime third-party dependencies.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
export ULPA_API_HOST=127.0.0.1
export ULPA_API_PORT=9896
export ULPA_LEDGER_PATH="$PWD/data/ulpa/invocations.jsonl"
export ULPA_API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
umask 077
printf '%s' "$ULPA_API_TOKEN" > .ulpa-api-token
ulpa-api
```

Open `http://127.0.0.1:9896/` on the same device. Paste the token into the owner-session field. The browser keeps the token in memory only; disconnect or reload clears it. Keep `.ulpa-api-token` private and out of version control.

## Architecture

```text
Owner browser (loopback)
  ├── GET /                         dashboard shell
  ├── GET /dashboard/style.css      static UI
  ├── GET /dashboard/app.js         static UI
  └── Authorization: Bearer token
       ├── GET /v1/status
       ├── GET /v1/ledger
       ├── GET /v1/comparison
       └── GET /v1/events?limit=N
                 │
                 ▼
        HashChainLedger (JSONL)
                 │
                 ▼
       verify_invocation() / five dimensions
```

The listener rejects non-loopback bind addresses. The dashboard assets are served without authentication, but every ledger/evidence endpoint requires the bearer token. The token is never embedded in HTML, JavaScript, a URL, localStorage, or a cookie. The server does not log request headers or bodies. A restrictive same-origin Content Security Policy is applied to dashboard assets.

## Evidence semantics

- Empty ledger → `NOT_RUN`, not PASS.
- Existing valid hash chain → `VALID`; this establishes chain continuity, not signer or provider identity.
- Broken chain → `QUARANTINE`; no automatic repair.
- Comparison → only events accepted by ULPA's existing five-dimension invocation verifier.
- Missing measurements → unknown; never converted to zero.
- Provider adapters, authoritative billing reconciliation, and production signed SCAR remain `NOT_CONNECTED` / `NOT_RUN` until their actual integrations are configured and verified.
- The dashboard does not initiate provider calls or fabricate accounting events.

## Runtime instrumentation

Use `ProviderInvocationRecorder` from `src/ulpa/runtime.py` at the actual serving adapter boundary. The HTTP append endpoint accepts strict metadata-only `AuditEvent` records from trusted local adapters. It rejects prompt/completion/content fields and rejects `VERIFIED` claims until an independent evidence verifier is wired into ingestion. An append receipt is `RECORDED_UNVERIFIED`, not a verification result.

## API

- `GET /v1/status` — implementation and evidence gate states.
- `GET /v1/ledger` — hash-chain integrity, entry count, head hash.
- `GET /v1/comparison` — verified-only model comparison.
- `GET /v1/events?limit=50` — sanitized metadata-only recent events.
- `POST /v1/invocations` — append a strict, unverified invocation event.

`PUT` and `DELETE` are denied. The dashboard exposes no write or delete controls.
