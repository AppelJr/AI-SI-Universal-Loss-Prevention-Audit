# AI/SI Universal Loss Prevention Audit (ULPA)

**Status:** Foundation implementation; not production-certified.

ULPA identifies and reduces operational loss in AI/software-intelligence workflows without collecting prompts, completions, embeddings, credentials, or raw provider payloads.

## Scope
- Count actual provider invocations independently from user questions.
- Correlate calls with opaque `invocation_ref` and `question_ref` values.
- Preserve unknowns as unknowns: null is not zero; estimates are not verified measurements.
- Reconcile evidence at the same granularity as each claim.
- Record metadata-only events in an append-only SHA-256 hash chain.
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
- Retry counts are not a proxy for discarded/corrected tokens.
- Preserve exact provider model identifiers; no silent alias normalization.
- Missing values remain null with explicit evidence status.

## Implementation
- `src/ulpa/contracts.py`: strict metadata-only event contract.
- `src/ulpa/ledger.py`: append-only JSONL hash-chain ledger.
- `src/ulpa/provider.py`: **Provider Verification Adapter Interface v1.0.1** (read-only; no concrete provider connected).
- `tests/test_provider_adapter.py`: common acceptance-test skeleton for the adapter contract.
- `tests/`: standard-library tests.

Run: `python -m unittest discover -s tests -v`

## Provider Verification Adapter Interface v1.0.1

Read-only interface. Field-level evidence status. Explicit capability declarations.

Key types: `ProviderVerificationAdapter`, `InvocationRecord`, `FieldEvidence`, `ReconciliationResult`, `ProviderCapabilities`.

Hard rules enforced by the interface:
- Aggregate evidence cannot verify an individual invocation.
- Discarded / correction tokens require an identifiable measurement source.
- Content-bearing fields are rejected.
- Zero is only permitted when actually measured; null is never coerced to zero.
- No silent model-identifier normalization.

### Outstanding production blockers

| Blocker | Status | Requirement |
|---|---|---|
| B1 — Shrink measurement | BLOCKED | Identifiable runtime or provider measurement source for discarded/correction tokens. No inferred values. |
| B2 — Multi-invocation correlation | BLOCKED | Unique `invocation_ref` per actual call; opaque `question_ref`; independent verification before aggregation. |

## Gate status
| Gate | Status | Reason |
|---|---|---|
| A — serving-runtime instrumentation | NOT_RUN | No serving runtime connected. |
| B1 — measured shrink/discard and correction sources | BLOCKED | No independent measurement source connected. |
| B2 — per-invocation identity and verification | BLOCKED | Runtime references and provider evidence not connected. |
| C — audit execution | NOT_RUN | No production audit run performed. |
| D — reporting | NOT_RUN | No verified production dataset. |
| E — leaderboard | BLOCKED | No eligible verified dataset. |

Unit tests do not advance production gates.

## Security limits
A hash chain detects modification relative to the retained chain. It does not authenticate the writer, prove provider origin, establish trusted time, or provide external anchoring. Do not describe a hash-only ledger as signed or provider-verified.

## Governance
Work is isolated on feature branches. No merge to `main` or deployment is performed without explicit acceptance after gate review.
