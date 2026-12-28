# Sovereignty AI Studio integration review

**Reviewed source:** AppelJr/Sovereignty-AI-Studio_v1.0.1, branch `Collaboration`.
**Target:** AppelJr/AI-SI-Universal-Loss-Prevention-Audit.
**Purpose:** transfer only the relevant audit controls; do not copy unrelated platform CI.

## Selected controls and target mapping

| Control | Source artifact | ULPA implementation |
|---|---|---|
| Repository watchdog | `.github/workflows/repository-watchdog.yml` | `.github/workflows/repository-watchdog.yml`, rewritten for ULPA inventory and SHA-256 Git object format |
| SCAR | `.github/workflows/scar.yml`, `scar/ledger.py` | `.github/workflows/scar.yml`, `src/ulpa/ledger.py`, `scripts/verify_scar.py` |
| Five-dimension gate | `.github/workflows/Diamond_5D_Memory_Core.yml`, `diamond-core/` | `.github/workflows/diamond-core.yml`, `src/ulpa/diamond.py`, invocation/accounting tests |
| Runtime invocation hook | `watchers/ai_model_watcher.py` contract pattern | `src/ulpa/runtime.py`, a transport-neutral per-invocation recorder |

The target workflows fetch the exact SHA-256 commit using native Git. They do not use actions/checkout and do not run workspace cleanup, deletion, truncation, or reset commands. Workflow triggers include feature branches so the dedicated integration branch is tested before any merge.

## Source artifacts intentionally not copied verbatim

1. Source Repository Watchdog validates 40-character commit IDs. That is incompatible with this target's SHA-256 Git object format and was not imported.
2. Source Diamond workflow expects a Rust `diamond-core/Cargo.toml` and grants `actions: write`. ULPA's current five-dimension implementation is Python; the target workflow tests that implementation instead and retains read-only `contents: read` permission.
3. Source SCAR workflow treats a missing SCAR directory or empty record set as SKIP, then unconditionally prints `SCAR_ATTESTATION=PASS`. That is not an attestation and was not imported.
4. Source `scripts/scar_pqc_attest.py` can create a new signing key in the runner workspace. A key generated for the same run is not an independently provisioned trust anchor. It must not be presented as owner-rooted or production attestation.
5. Source `sovereign/scar/ledger.py` reports `durable == False`; it is process-memory-only. The source AI model watcher itself denies routing when SCAR is not durable. This is a real production blocker, not a CI test failure.
6. Source `backend/inference/xai_adapter.js` explicitly returns `CALL_NOT_IMPLEMENTED` even when configured. Source `backend/inference/router.js` currently routes external execution through that adapter. The company-pipe layer accepts an injected adapter rather than implementing provider HTTP. These files do not demonstrate live xAI provider invocation instrumentation.
7. Source model-selection code normalizes aliases and the generic sovereign API wrapper returns response text; the inspected path does not expose independently verified per-invocation token and billing evidence for OpenAI, Anthropic, and xAI.

## Evidence-surface reconciliation — 2026-12-15

The device-side Ed25519 evidence supplied in the iSH recovery transcript and the ULPA application ledger are separate systems:

- The device transcript contains a successful OpenSSH Ed25519 verification for the named `scar-event.json` under namespace `scar`, and a tamper-test rejection for the modified event. The owner reports the attribution receipt and final-seal signature checks as completed; the supplied final-seal excerpt includes SHA3-512 digests and a final status line, but not the verifier's success line.
- ULPA's invocation and identity-financial application ledgers use BLAKE3-only JSONL integrity chains; non-BLAKE3 records are rejected. Its verifier establishes chain continuity only; it does not authenticate a signer or provider.
- `src/ulpa/attestation.py` defines the signed-SCAR sink and independent-verifier boundary. `src/ulpa/runtime.py` can call that boundary when a sink and verifier are configured. This code does not establish that a persistent GateOne sink, owner-rooted trust configuration, and independent verifier are connected in the live serving runtime.
- Owner-side device signing and tamper-rejection evidence is supplied and is treated as completed owner work. Engineering must connect the already-provisioned trust material to the persistent sink and independent verifier, then exercise the actual runtime path. No repeat device signing is requested.

These statements are complementary, not contradictory: a signature on a device-side artifact is not proof that every ULPA runtime event is signed, persisted, or independently verified.

## What the new ULPA runtime hook does

`ProviderInvocationRecorder` wraps a synchronous or asynchronous provider call and creates a unique invocation reference for each actual call. The caller supplies an opaque question reference and an event factory that extracts only allowlisted metadata. The ledger receives the validated `AuditEvent`, never the raw provider result. Provider errors are recorded as failed invocations and then re-raised. A claimed VERIFIED event is downgraded to UNVERIFIABLE/QUARANTINE unless an independent verifier explicitly returns true.

The hook is not connected to the Studio serving router in this repository. The current target contains no provider-serving runtime or concrete provider evidence adapters. Therefore this addition is an implemented integration boundary, not proof of live production instrumentation.

## Gate status after this change

| Gate | Status | Evidence / remaining dependency |
|---|---|---|
| ULPA runtime recorder implementation | IMPLEMENTED | `src/ulpa/runtime.py`; tests in `tests/test_runtime.py` |
| Runtime recorder unit tests | PASS — 45 tests executed | PR #11 run [49434565430](https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit/actions/runs/49434565430), commit `85e3b18355ef0cd06bf7ff11f2369e96bc668708b59a5d6881157850cedf4725`; unittest log ends `Ran 45 tests` / `OK` |
| Studio serving-router integration | IMPLEMENTATION REQUIRED | Engineering change to the serving repository and actual provider call sites |
| OpenAI / Anthropic / xAI per-invocation usage | IMPLEMENTATION REQUIRED | Instrument actual call sites and ingest provider-specific per-invocation usage/billing evidence |
| SCAR hash-chain integrity | TESTABLE | Target JSONL ledger verifier |
| SCAR durable production storage | IMPLEMENTATION REQUIRED | Connect the durable owner-rooted sink, persistence/backup, locking, and external anchoring |
| Owner-rooted cryptographic SCAR signature | OWNER EVIDENCE SUPPLIED; RUNTIME WIRING REQUIRED | Consume the owner's existing ML-DSA-87 primary and Ed25519 companion trust material; verify exact stored records independently |
| 5D invocation gate | IMPLEMENTED | `src/ulpa/diamond.py` |
| Watchdog / adapted CI | IMPLEMENTED | Four target workflows, branch-triggered and SHA-256-aware |

**No production certification is implied by unit tests or workflow success.** Missing ledger/signing material remains NOT_RUN or BLOCKED; it must never be converted to PASS.

## ULPA-FIN-001 financial measurement extension

The feature branch adds a separate `ulpa.financial/1.0` contract without changing the existing `ulpa.event/1.0` allowlist or serialized shape.

| Gate | Status | Evidence / remaining dependency |
|---|---|---|
| Per-identity financial ledger binding | IMPLEMENTED — unit verification pending | `IdentityFinancialLedger`; one hashed storage path and genesis per identity; append rejects identity mismatch |
| Cross-identity aggregation | NOT IMPLEMENTED | No pooling or cross-identity aggregation API is provided |
| Subscription / API / internal serving lanes | IMPLEMENTED — unit verification pending | Separate `FinancialLane` values and lane-specific authoritative evidence sources |
| Projected savings arithmetic | IMPLEMENTED — unit verification pending | Exact integer minor-unit delta; `COUNTERFACTUAL_MODEL / PENDING` |
| Billing reconciliation | IMPLEMENTATION REQUIRED | Connect same-identity/same-lane authoritative evidence and independent verification; no estimated/list-price value may be promoted to billed cost |
| Independently verified savings | DATA-DEPENDENT | Derive only after same-scope baseline/intervention records reconcile and the exact counterfactual packet independently verifies |
| Temperature contract | IMPLEMENTED — unit verification pending | `validate_model_temperature` rejects values above 0.3; provider-serving enforcement is NOT_RUN |
| Domain-specific medical/banking/military/education validation | NOT_RUN | This is an accounting metadata contract, not a clinical or domain decision engine; deployment validation remains separate |
| Production SCAR signing | OWNER EVIDENCE SUPPLIED; RUNTIME WIRING REQUIRED | Use existing owner-provisioned ML-DSA-87 and Ed25519 keys; connect pinned public keys, durable sink, and independent verifier |
| New financial acceptance tests | PASS — 60 tests executed | `tests/test_financial.py` plus existing suite; ULPA tests run 113 / job 152374332960, `Ran 60 tests` / `OK`; repository watchdog, SCAR, and runtime conformance also PASS on commit `3b0130e2e0e48ea0a4fef851e88098d6250e1d4f05f8457afab15db48ce14481` |

The tests use local deterministic fixtures only for contract and arithmetic checks. They do not simulate provider integrations, billing exports, or production signatures. A unit-test PASS cannot advance provider evidence or production SCAR gates.


## Application hash policy reconciliation

The active ULPA invocation ledger and identity-financial ledger now use BLAKE3 for genesis, record hashes, and identity-derived storage paths. The verifier rejects records without the explicit BLAKE3 profile; historical SHA-256 application records are not silently accepted or migrated. Any required legacy preservation must be handled as a separately authorized, offline migration with original bytes and provenance retained. SHA-256 is limited to GitHub Actions/workflow-job and Git object/build provenance uses.

GateOne SCAR new-event profile is BLAKE3-512. The currently inspected event signer remains Ed25519. ML-DSA-87 plus Ed25519 dual signing of SCAR events remains NOT_IMPLEMENTED / NOT_VERIFIED; the separate ML-DSA authorization-receipt path does not satisfy that requirement.
