[![Repository Watchdog](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/repository-watchdog.yml/badge.svg)](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/repository-watchdog.yml) [![5D Diamond Core — Audit Evidence Gate](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/diamond-core.yml/badge.svg)](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/diamond-core.yml) [![SCAR — Sovereign Compliance Audit Record](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/scar.yml/badge.svg)](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/scar.yml) [![CI — Sovereign Device Validation](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/Sovereign_CI.yml/badge.svg)](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/Sovereign_CI.yml) [![ULPA tests](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/tests.yml/badge.svg)](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/workflows/tests.yml)
# AI/SI Universal Loss Prevention Audit (ULPA)

**Status:** Foundation implementation. Owner-side device signing and tamper-rejection evidence has been supplied. Remaining work is repository/runtime integration and independent verification; no repeat device-signing action is requested from the owner.

### Evidence status reconciliation — 2026-12-15

The repository ledger and the separately captured iSH device-signing evidence are different evidence surfaces. Their statuses must not be combined:

| Evidence surface | Algorithm / mechanism | Current status | What it establishes |
|---|---|---|---|
| ULPA application ledgers (`src/ulpa/ledger.py`, `src/ulpa/financial.py`) | BLAKE3-only append-only JSONL hash chains | Implemented on feature branch; runtime verification pending | Ledger continuity and tamper detection relative to retained chain; not signer identity or provider origin |
| Device-side SCAR event (`scar-event.json`) | OpenSSH Ed25519, namespace `scar` | Signature verification and tamper rejection are evidenced in the supplied iSH transcript | Authenticity/integrity of that specific signed event under the listed trusted signer |
| Device attribution receipt and final-seal artifacts | Ed25519 / SHA3-512 artifact digests | Reported verified by the owner; the supplied final-seal excerpt includes digests and final status but not the verifier success line | Evidence limited to those named device artifacts; not proof of ULPA runtime integration |
| ULPA-to-GateOne signed SCAR adapter (`src/ulpa/attestation.py`, `src/ulpa/runtime.py`) | Sink contract plus independent verifier callback | Integration boundary implemented; live durable sink and independent production verifier NOT_RUN / NOT_VERIFIED | No claim that production ULPA invocations currently reach a persistent, owner-rooted signed SCAR ledger |
| Production provider instrumentation and billing evidence | Provider-specific adapters and authoritative evidence | BLOCKED / NOT_RUN as detailed in the gates below | No production invocation accounting or billing reconciliation claim |

The device-side Ed25519 evidence does **not** replace or upgrade ULPA's BLAKE3 application ledger. Conversely, the ULPA hash-chain description does **not** negate the separately verified device signatures. The two mechanisms serve different purposes and remain separately reported until a live, durable, independently verified adapter connects them.

ULPA identifies and reduces operational loss in AI/software-intelligence workflows without collecting prompts, completions, embeddings, credentials, or raw provider payloads.

## Scope
- Count actual provider invocations independently from user questions.
- Correlate calls with opaque `invocation_ref` and `question_ref` values.
- Preserve unknowns as unknowns: null is not zero; estimates are not verified measurements.
- Reconcile evidence at the same granularity as each claim.
- Record metadata-only events in an append-only BLAKE3 hash chain.
- Separate provider verification, ledger integrity, and authorization.

## Loss categories
Duplicate execution; unnecessary retry; wrong-model selection; failed request; context waste; placeholder delivery; unverified claim. These are classifications, not numeric savings claims.

## Privacy boundary
The event contract is allowlist-based and rejects unknown/content-bearing fields. Never retain prompts, completions, message text, embeddings, raw provider payloads, credentials, access tokens, or direct personal identifiers. Correlation references must be opaque and non-reversible.

## Evidence rules
- One event is one actual provider invocation, not one user question.
- Every invocation has a unique opaque reference. Related invocations may share an opaque question reference.
- Aggregate only after each included invocation independently passes verification.
- Aggregate evidence cannot verify an individual invocation.
- Cost requires provider billing evidence; token arithmetic is insufficient.
- Billed cost records require a provider billing export or signed provider record reference; published list-price estimates use a separate type.
- Retry counts are not a proxy for discarded/corrected tokens.
- Preserve exact provider model identifiers; no silent alias normalization.
- Missing values remain null with explicit evidence status.

## Implementation
- `src/ulpa/contracts.py`: strict metadata-only event contract.
- `src/ulpa/ledger.py`: append-only JSONL hash-chain ledger.
- `src/ulpa/diamond.py`: fail-closed identity, temporal, context, provenance, and authority gate for invocation-level claims.
- `src/ulpa/pricing.py`: exact-model input/output list-price calculator; estimates remain separate from billed costs.
- `src/ulpa/provider.py`: **Provider Verification Adapter Interface v1.0.1** (read-only evidence contract).
- `src/ulpa/adapters.py`: synchronous provider-call wrappers for OpenAI, Anthropic, and xAI usage metadata; response usage remains PENDING until independently verified.
- `tests/test_provider_adapter.py`: common acceptance-test skeleton for the adapter contract.
- `tests/`: standard-library tests.

Run: `PYTHONPATH=src python -m unittest discover -s tests -v`

## Production dashboard and API

The ULPA API terminates TLS natively on the configured production network interface at TCP 443. It loads the actual certificate chain and private key; there is no loopback HTTP proxy, public port 9880, or plaintext HTTP application listener. Developer services 9897, 9898, and 9899 remain separate.

Install on a Linux/systemd host with Python 3.11+, OpenSSL, curl, iproute2, public DNS, a valid hostname-matched full-chain certificate and matching private key, and an external firewall rule permitting TCP 443:

```sh
sudo deploy/production/install.sh <production-hostname> <fullchain.pem> <privkey.pem> "$PWD"
```

The installer validates certificate SAN, expiry and key match; checks port availability before mutation; stages a release; installs protected TLS files; configures the service to bind the network interface on 443; starts the systemd service; and verifies the live listener, service identity, effective bind capability, and local certificate-validated TLS health. It rolls back the prior service configuration if activation or verification fails. This is local runtime evidence, not public reachability. Run [the independent public probe](deploy/production/verify-public.sh) from a separate network to verify public DNS, certificate validation, external TLS, and authenticated health. See [docs/PRODUCTION.md](docs/PRODUCTION.md).

The browser bearer token remains in memory only. API data routes require authentication. The server does not log request headers or bodies.

### Dashboard and evidence gates

- Service and ledger integrity status, with an empty ledger reported as `NOT_RUN`.
- Verified invocation comparison using the existing five-dimension ULPA verifier.
- Recent metadata-only invocation records.
- Explicit provider-adapter, billing-reconciliation, signed-SCAR, and production-certification states.
- No automatic ledger repair, estimated savings leaderboard, or fabricated zero values.

Trusted serving adapters use `ProviderInvocationRecorder` at the actual provider call boundary. The HTTP append endpoint is an integration boundary, not proof a provider was called. It rejects `VERIFIED` status unless an independent verifier is integrated.

## Provider Verification Adapter Interface v1.0.1

Read-only interface. Field-level evidence status. Explicit capability declarations.

Key types: `ProviderVerificationAdapter`, `InvocationRecord`, `FieldEvidence`, `ReconciliationResult`, `ProviderCapabilities`.

Hard rules enforced by the interface:
- Aggregate evidence cannot verify an individual invocation.
- Discarded / correction tokens require an identifiable measurement source.
- Content-bearing fields are rejected.
- Zero is only permitted when actually measured; null is never coerced to zero.
- No silent model-identifier normalization.

### Verified model comparison and price estimates

`HashChainLedger.verified_model_comparison(rate_cards=...)` includes only events that pass the five dimensions in order: identity, timestamp validity, model context, invocation-level provenance, and verified evidence status. Aggregate-only evidence is excluded, and the report counts excluded records rather than treating unknown values as zero. It reports exact provider/model identifiers, token/reply/retry totals, outcomes, and billed costs by currency; it does not invent an overall quality ranking.

`RateCard.calculate()` computes a **published list-price estimate** from verified input/output token counts and a dated HTTPS source. A missing token count makes the total incomplete. Comparisons can show the published input/output price per million tokens and calculate list-price estimates from each verified invocation. Estimates remain separate from provider-billed cost and are never counted as verified charges. Rate cards must be populated from official provider pricing documentation; the repository currently ships no provider rates and does not scrape pricing pages.

GitHub Copilot's documented usage-metrics API provides daily or 28-day reports and AI-credit usage, but AI credits are not broken down by feature, model, or billing total. Those aggregate reports cannot verify per-turn token counts or costs and must not be mixed into the invocation-level comparison. See [Copilot usage metrics API fields](https://docs.github.com/en/copilot/reference/copilot-usage-metrics/metrics-api-fields).

### Production integration work — engineering-owned

| Blocker | Status | Requirement |
|---|---|---|
| B1 — Shrink measurement | IMPLEMENTATION REQUIRED | Connect an identifiable runtime or provider measurement source for discarded/correction tokens. Never infer values. |
| B2 — Multi-invocation correlation | IMPLEMENTATION REQUIRED | Wire unique `invocation_ref` at every actual call, opaque `question_ref`, and per-invocation independent verification before aggregation. |

## Gate status
| Gate | Status | Reason |
|---|---|---|
| A — serving-runtime instrumentation | IMPLEMENTATION REQUIRED | Connect the actual serving runtime to the recorder at each provider call boundary. |
| B1 — measured shrink/discard and correction sources | IMPLEMENTATION REQUIRED | Connect an independently attributable measurement source. |
| B2 — per-invocation identity and verification | IMPLEMENTATION REQUIRED | Connect runtime references and per-invocation provider evidence. |
| C — audit execution | EXECUTION AFTER INTEGRATION | Run the production audit after serving instrumentation and evidence ingestion are connected. |
| D — reporting | DATA-DEPENDENT | Generate reports from the resulting independently verified invocation dataset. |
| E — leaderboard | DATA-DEPENDENT | Publish only after eligible invocation records independently verify; never manufacture a ranking. |

Unit tests do not advance production gates.

## ULPA-FIN-001 — Identity-isolated financial measurement

See [ULPA-FIN-001.md](ULPA-FIN-001.md) for the additive financial contract.

- Financial records use the separate strict `ulpa.financial/1.0` schema; legacy `ulpa.event/1.0` remains unchanged.
- Each opaque identity has its own ledger path and independent hash-chain genesis. Cross-identity writes/reconciliation are rejected; no pooling API exists.
- Subscription economics, API token expenditure, and internal serving costs remain separate accounting lanes and are never summed.
- Every numeric measure requires a unit, evidence class, and verification status. Unknown remains null; decimal arithmetic rejects binary floats.
- Projected, estimated, reconciled, and independently verified savings remain distinct.
- Reconciliation requires same-identity, same-lane authoritative evidence plus independent evidence verification. No provider evidence is fabricated.
- The model-temperature validator rejects values above 0.3; connect it to the actual serving path as part of runtime integration.
- OpenAI / Anthropic / xAI billing evidence requires provider-specific authoritative evidence ingestion. Owner-side signing is supplied; engineering must wire the durable SCAR sink, trusted public-key configuration, and independent signature verification. No repeat key-generation or signing action is requested from the owner.

Run the additional financial contract tests with the existing suite:
`PYTHONPATH=src python -m unittest discover -s tests -v`.

## Security limits
A hash chain detects modification relative to the retained chain. It does not authenticate the writer, prove provider origin, establish trusted time, or provide external anchoring. Do not describe a hash-only ledger as signed or provider-verified.

## Governance
Work is isolated on feature branches. No merge to `main` or deployment is performed without explicit acceptance after gate review.


## Runtime invocation hook

`src/ulpa/runtime.py` provides `ProviderInvocationRecorder` for synchronous and asynchronous serving adapters. It assigns one unique invocation reference per actual provider call, requires an opaque question reference, records success/failure metadata to the append-only ledger, and fails closed if the audit append fails. A VERIFIED event is downgraded to UNVERIFIABLE/QUARANTINE unless an independent evidence verifier returns true.

The hook and provider wrappers are runtime integration boundaries; they are not a claim that a live provider-serving router is connected. The caller must wrap each actual SDK call with `invoke_provider` or `invoke_provider_async`; no provider-serving router is connected in this repository. See [INTEGRATION-REVIEW.md](INTEGRATION-REVIEW.md) for the source-repository mapping, excluded workflows, and production blockers.


## Device SCAR Evidence Update — 2026-12-15

A December 2026 iSH recovery session recorded a device-side Ed25519 evidence chain. Captured terminal evidence includes successful OpenSSH verification of the `scar-event.json` signature for signer `Derek` under namespace `scar`, plus a tamper test that rejected a modified event. The event and attribution receipt signatures were reported verified in the recovery session. The owner reports that final-seal signature verification was also executed earlier in shell history; the supplied final-seal excerpt captures the SHA3-512 digests and final status output, but not the verifier's `Good "scar" signature` line itself.

Final-seal manifest SHA3-512:

```text
2bea057829a468bd92f502bcd94bc44896c4d211ffea8caa86d27a67672c749cb0306353c278da80a501715ad5b6f4ec7e6d88a352db081ebfe1b4bcf0ce8471
```

Final-seal signature-file SHA3-512:

```text
cb85d1540363e30d1fb693a839d0b0995a054ae3abdf5166d79c962107d54633fef1e7b6c79c43f44d221f2ba002461fbda925209412fd8cee02797b0406c902
```

The recovery dump reports `operations.jsonl` as 21 valid JSON records, including the owner-requested shell-recovery event. These device-side signatures and digests establish evidence for the named artifacts only. They do **not** by themselves prove that this repository's runtime emits signed SCAR records, that a remote/Merkle anchor exists, or that the separate recovery delivery archive was completed. Preserve those distinctions in repository-specific implementation and release claims. The device recovery record also reports `commands.history` absent at its configured path and `scarlog.sh` not persisted; those remain open recovery-tooling items.


## Cryptographic hash policy

ULPA application-level invocation and identity-financial ledgers use BLAKE3 for genesis, record chaining, and identity-derived storage paths. New application-ledger entries require an explicit BLAKE3 profile. Existing unversioned BLAKE3 records remain verifiable under their legacy profile. Existing unversioned SHA-256 records are read/verify-only under the named legacy compatibility profile; no new SHA-256 ledger entries are appended. Preserve legacy ledger bytes; do not rewrite or silently migrate them. If the legacy verifier is unavailable, report BLOCKED/UNVERIFIABLE. SHA-256 is reserved solely for exact-byte integrity checks of YAML/YML workflow files; it is not an application-ledger hash or fallback.

GateOne SCAR new-event chains require BLAKE3-512. The inspected event signer remains Ed25519. ML-DSA-87 plus Ed25519 dual-signature SCAR events are NOT_IMPLEMENTED / NOT_VERIFIED; a separate ML-DSA authorization receipt is not equivalent.


## SCAR device-signature evidence correction — 2026-12-29

The latest owner-provided iSH evidence reference `device-scar-001` is **SIGNED / ED25519 VERIFIED — PASS**. It is a separate event from the previously documented December 15 device artifacts above; do not merge their hashes or provenance.

- Event timestamp: `2026-12-11T14:03:00Z`.
- Signature: OpenSSH SSHSIG, Ed25519, namespace `scar`, detached file `event.json.sig`.
- `ssh-keygen -Y verify -f allowed_signers -I Derek -n scar -s event.json.sig` returned `Good "scar" signature for Derek` (key fingerprint `SHA256:SJnfIL40HIANkOq52twnHOpAkPMvfVTppFPN8hfDRq0`).
- Exact event-byte SHA-256: `5f871b11155e1c0f3240766b58960213644a63e1cdd99490f0ab5a86c5af8f25`; checksum verification returned `event.json: OK`.
- Bundle checksum verification returned OK for `event.json`, `event.json.sig`, `allowed_signers`, and `verification.txt`.

| Claim | Correct status for `device-scar-001` |
|---|---|
| Ed25519 event signature | **SIGNED / VERIFIED — PASS** |
| SHA-256 event and bundle integrity | **PASS** |
| Provider usage / billing measurement | **PENDING_MEASUREMENT** |
| Persistent SCAR ledger append and read-back | **NOT_ESTABLISHED** |
| BLAKE3 event hash and chain finalization | **NOT_ESTABLISHED** |
| Merkle inclusion | **NOT_ESTABLISHED** |
| ML-DSA-87 signature on this SCAR event | **NOT_ESTABLISHED** |
| ML-DSA-87 + Ed25519 dual-signature on this SCAR event | **NOT_ESTABLISHED** |

This evidence proves the Ed25519 signature for the named event; it does not prove ULPA runtime instrumentation, invocation-level provider measurement, billing reconciliation, persistent ledger inclusion, BLAKE3 chain finalization, Merkle inclusion, or ML-DSA-87 signing of this event. Do not call this event unsigned or signature-unverified. Do not transfer its signature PASS to the independent ULPA production gates. The transcript was supplied by the owner; this README update does not claim that this repository independently re-ran the terminal verification or appended the event to its ledger.
