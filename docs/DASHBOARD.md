# ULPA dashboard

The dashboard is served by the canonical ULPA API and reads the same append-only ledger used by `HashChainLedger` and `ProviderInvocationRecorder`.

## Production access

The production ULPA service terminates TLS itself on the configured network interface at TCP 443. It loads the configured certificate chain and private key. No loopback HTTP proxy, public port 9880, or plaintext application listener is used. The installer performs live local service checks; public DNS and external TLS remain unverified until [verify-public.sh](../deploy/production/verify-public.sh) succeeds from a separate network. See [PRODUCTION.md](PRODUCTION.md).

Developer services on 9897, 9898, and 9899 remain separate from the ULPA production endpoint.

## Local development

For non-production integration environments, supply an explicitly assigned interface, a deliberately allocated port, a valid TLS certificate/key pair, and a hostname allowlist. The API has no implicit loopback or ephemeral-port defaults. Production requires TCP 443 or explicitly configured 9443. There is no plaintext HTTP mode.

## Architecture

```text
Owner / provider / institution client
            |
            | TLS 1.2 / 1.3 :443
            v
      ULPA native TLS listener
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
