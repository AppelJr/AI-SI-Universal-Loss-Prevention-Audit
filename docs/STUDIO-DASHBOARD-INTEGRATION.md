# Studio ↔ ULPA integration

## Components

- Canonical accounting implementation: `src/ulpa/` in `AppelJr/AI-SI-Universal-Loss-Prevention-Audit`.
- Authenticated loopback API: `src/ulpa/http_api.py`, default port `9896`.
- Studio dashboard proxy: `server_9898.js` exposes read-only same-origin routes under `/api/ulpa/`.
- Dashboard projection: `ulpa-dashboard.js`.

The ULPA API binds only to loopback. The Studio proxy keeps the bearer token on the server and never sends it to browser JavaScript. The browser can read status, ledger integrity, verified-only comparison, and sanitized invocation metadata. It cannot write, delete, or change accounting records.

## Start ULPA

From the ULPA repository root, with Python 3.11 or later:

```sh
export ULPA_API_HOST=127.0.0.1
export ULPA_API_PORT=9896
export ULPA_LEDGER_PATH="$PWD/data/ulpa/invocations.jsonl"
export ULPA_API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
umask 077
printf '%s' "$ULPA_API_TOKEN" > .ulpa-api-token
PYTHONPATH=src python scripts/ulpa_api.py
```

Keep `.ulpa-api-token` private. Do not commit it or paste it into the dashboard. Configure the same value as `ULPA_API_TOKEN` in the Studio server process environment.

## Start Studio dashboard

Set these server-side variables before starting `server_9898.js`:

```sh
ULPA_API_HOST=127.0.0.1
ULPA_API_PORT=9896
ULPA_API_TOKEN=<same-private-token>
```

In the Studio repository's own shell, load the same token without printing it and start the dashboard:

```sh
export ULPA_API_HOST=127.0.0.1
export ULPA_API_PORT=9896
export ULPA_API_TOKEN="$(cat /absolute/path/to/AI-SI-Universal-Loss-Prevention-Audit/.ulpa-api-token)"
npm run dashboard
```

The dashboard listens on port `9898`. The dashboard calls only:

- `GET /api/ulpa/status`
- `GET /api/ulpa/ledger`
- `GET /api/ulpa/comparison`
- `GET /api/ulpa/events?limit=30`

The proxy permits only loopback upstreams and those exact read-only routes. Browser clients cannot supply or override the upstream token.

## Invocation ingestion

Trusted local serving adapters may submit a strict `ulpa.event/1.0` object to `POST /v1/invocations` using the bearer token. The endpoint enforces the existing `AuditEvent` allowlist, unique `invocation_ref`, and append-only ledger verification. Prompt, completion, raw payload, credentials, and unknown fields are rejected.

An event claiming `VERIFIED` is rejected until an independent evidence verifier is wired into the ingestion path. Successful append returns `RECORDED_UNVERIFIED`, not PASS. The API does not create provider adapters or initiate model calls.

## Status semantics

- Empty ledger: integrity `NOT_RUN`.
- Existing, successfully checked ledger: integrity `VALID`.
- Broken ledger: API returns `503 QUARANTINE`; no automatic repair.
- Provider adapters: `NOT_CONNECTED` until a real serving adapter is connected.
- Billing reconciliation and signed SCAR: `NOT_RUN` until authoritative evidence, an externally provisioned signer, durable sink, and independent verifier are configured and exercised.
- Comparison includes only invocation records accepted by the existing five-dimension ULPA verifier. Estimates are never presented as billed costs.

## Remaining production integration

The Studio's currently inspected xAI adapter returns `CALL_NOT_IMPLEMENTED` when configured. That is not a provider invocation. Therefore this integration does not claim live xAI/OpenAI/Anthropic invocation accounting. Connect a real authorized provider call site through `ProviderInvocationRecorder` and supply an independent evidence verifier before the dashboard can show verified provider records. Production signed SCAR remains separate from the ULPA SHA-256 hash chain.
