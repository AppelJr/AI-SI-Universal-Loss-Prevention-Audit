# ULPA dashboard

The dashboard is served by the canonical ULPA API and reads the same append-only ledger used by `HashChainLedger` and `ProviderInvocationRecorder`.

## Production access

Use the production deployment in [PRODUCTION.md](PRODUCTION.md). The public application endpoint is HTTPS on TCP 443. Nginx terminates TLS and proxies to the ULPA API on `127.0.0.1:9880`. TCP 80 only redirects to HTTPS. The ULPA process refuses non-loopback binds.

Do not publish the development services on 9897, 9898, or 9899. They remain separate and are not the ULPA production endpoint.

## Local development

Python 3.11+ is required. For isolated development, run the API on loopback only:

```sh
export ULPA_API_HOST=127.0.0.1
export ULPA_API_PORT=9880
export ULPA_LEDGER_PATH="$PWD/data/ulpa/invocations.jsonl"
export ULPA_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
PYTHONPATH=src python3 -m ulpa.http_api
```

The local development listener is plain HTTP and must not be exposed to a network. It is not a production deployment and does not provide a public URL.

## Architecture

```text
Owner browser
    |
    | HTTPS :443
    v
Nginx TLS ingress
    |
    | HTTP on loopback only
    v
127.0.0.1:9880
    |
    +--> authenticated ULPA API
    |
    +--> canonical JSONL ledger
```

Dashboard HTML/CSS/JS contain no bearer token or provider credentials. All ledger/evidence API routes require the bearer token. The token is held in browser memory only and is cleared on disconnect or reload. The server does not log request headers or bodies. A restrictive same-origin Content Security Policy is applied to dashboard assets.

## Evidence semantics

- Empty ledger -> `NOT_RUN`, not PASS.
- Existing valid hash chain -> `VALID`; this establishes chain continuity, not signer or provider identity.
- Broken chain -> `QUARANTINE`; no automatic repair.
- Comparison -> only events accepted by ULPA's existing five-dimension invocation verifier.
- Missing measurements -> unknown; never converted to zero.
- Provider adapters, authoritative billing reconciliation, and production signed SCAR remain `NOT_CONNECTED` / `NOT_RUN` until their actual integrations are configured and verified.
- The dashboard does not initiate provider calls or fabricate accounting events.

## Runtime instrumentation

Use `ProviderInvocationRecorder` from `src/ulpa/runtime.py` at the actual serving adapter boundary. The HTTP append endpoint accepts strict metadata-only `AuditEvent` records from trusted local adapters. It rejects prompt/completion/content fields and rejects `VERIFIED` claims until an independent verifier is wired into ingestion. An append receipt is `RECORDED_UNVERIFIED`, not a verification result.

## API

- `GET /v1/status` — implementation and evidence gate states.
- `GET /v1/ledger` — hash-chain integrity, entry count, head hash.
- `GET /v1/comparison` — verified-only model comparison.
- `GET /v1/events?limit=50` — sanitized metadata-only recent events.
- `POST /v1/invocations` — append a strict, unverified invocation event.

`PUT` and `DELETE` are denied. The dashboard exposes no write or delete controls.
