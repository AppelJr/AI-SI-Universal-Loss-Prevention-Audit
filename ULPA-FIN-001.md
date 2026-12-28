# ULPA-FIN-001 — Identity-Isolated Financial Measurement

**Contract:** ULPA-FIN-001  
**Implementation schema:** `ulpa.financial/1.0`  
**Compatibility:** Existing `ulpa.event/1.0` is unchanged and remains readable. Financial events use a separate strict schema.  
**Implementation status:** Feature-branch implementation. Owner-side device signing evidence is supplied; production integration remains an engineering delivery responsibility.

## Cryptographic ledger profile

The application ledger uses BLAKE3 for its genesis, per-record hash chain, and identity-derived storage path. Non-BLAKE3 application records are rejected; SHA-256 is not a financial-ledger fallback. SHA-256 is reserved for GitHub Actions/workflow-job and Git object/build provenance checks. Historical non-BLAKE3 ledger bytes must be preserved separately; migration requires separate authorization and provenance-preserving verification.

## Cryptographic ledger profile

The application ledger uses BLAKE3 for its genesis, per-record hash chain, and identity-derived storage path. Non-BLAKE3 application records are rejected; SHA-256 is not a financial-ledger fallback. SHA-256 is reserved for GitHub Actions/workflow-job and Git object/build provenance checks. Historical non-BLAKE3 ledger bytes must be preserved separately; migration requires separate authorization and provenance-preserving verification.

## Non-negotiable invariants


1. Every financial event has exactly one opaque `identity_id`.
2. Each identity writes to its own ledger path and independent hash-chain genesis. Cross-identity append and reconciliation are rejected. No shared chain, pooling, or cross-identity aggregation API is provided.
3. Every numeric measure carries an explicit unit, evidence class, and verification status. Binary floating-point values are rejected; decimal arithmetic is exact and monetary amounts use integer minor currency units.
4. Unknown is not zero. Missing amounts remain null; a null amount cannot be reconciled or used in arithmetic.
5. Subscription economics, API token expenditure, and internal serving costs are separate lanes. There is no lane-summing operation and no conversion between these lanes.
6. Projected, estimated, reconciled, and independently verified savings are distinct fields with distinct evidence/status semantics. Projected arithmetic is never promoted to billed or verified savings.
7. Reconciliation requires same-identity, same-lane authoritative evidence, exact evidence-reference binding, an independent evidence verifier, and an exact amount/currency match. Provider billing exports and signed provider records are the only API-expenditure sources accepted.
8. Prompt, completion, message, raw payload, credential, and other unrecognized fields are rejected by the financial-event allowlist.

## Accounting lanes

| Lane | Meaning | Authoritative source class |
|---|---|---|
| `SUBSCRIPTION_ECONOMICS` | Subscription invoice/contract economics; not marginal token cost | `SUBSCRIPTION_INVOICE` |
| `API_TOKEN_EXPENDITURE` | Actual API billed expenditure; distinct from list-price estimates | `PROVIDER_BILLING_EXPORT` or `SIGNED_PROVIDER_RECORD` |
| `INTERNAL_SERVING_COST` | Provider-internal serving cost, requiring internal cost evidence | `INTERNAL_COST_LEDGER` |

Published list price is represented only as `PUBLISHED_LIST_PRICE_ESTIMATE` within the API lane. It is not billed expenditure. No lane is interchangeable or additive with another.

## Savings semantics

- **Projected:** Exact baseline-minus-intervention arithmetic, labeled `COUNTERFACTUAL_MODEL / PENDING`.
- **Estimated:** A separate estimate field; it remains unverified unless its own evidence supports a stronger status.
- **Reconciled:** Derived only after both baseline and intervention records reconcile against authoritative evidence bound to the same identity, lane, currency, and evidence references.
- **Independently verified:** Emitted only after a separately supplied verifier validates the exact reconciliation packet. Missing verifier is `BLOCKED`; a false/indeterminate verifier does not produce a verified amount.

Counterfactual comparisons require explicit scope and quality-equivalence references. A comparison without equivalent scope/quality is not an eligible savings claim.

## Domain precision and temperature

Financial values use integer minor currency units; decimal-derived measures use `Decimal` and are never silently rounded. Units, evidence class, and verification status are mandatory on every `FinancialMeasure`.

The model-temperature validator rejects values above **0.3**. It is a contract primitive; it does not imply that an external provider-serving runtime is connected or that all deployed inference paths currently enforce the validator.

Domain metadata is retained as a non-content label. For medical intake, an unknown injury class remains unknown; examples such as brain tumor, projectile wound, stab wound, glass injury, fall, and vehicle collision are not inferred or normalized by this accounting engine. This contract is not a diagnostic, triage, or treatment engine. Banking, military, education, and medical deployments require domain-specific validation and owner-approved controls before production use.

## SCAR and production evidence

- No provider adapter is created or simulated by this change.
- OpenAI, Anthropic, and xAI per-invocation billing evidence requires engineering integration of provider-specific authoritative sources and independent verifiers. No additional owner-side key or signing action is requested.
- Existing list-price calculations remain estimates and cannot be used as invoice reconciliation.
- Owner-side SCAR signing is supplied. Engineering must connect the existing ML-DSA-87 primary and Ed25519 companion trust material, durable sink, and independent signature verifier to the runtime.
- Hash-chain integrity is not signer authentication, provider authentication, trusted time, or external anchoring.

## Verification boundary

The new unit tests exercise contract validation, privacy rejection, identity isolation, independent chain genesis, cross-identity and cross-lane rejection, unknown-versus-zero handling, projected arithmetic, and temperature validation. Test fixtures are not provider billing evidence or production signatures. CI results must be inspected from the actual run; no test result implies production certification.
