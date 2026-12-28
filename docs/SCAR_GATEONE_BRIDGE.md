# ULPA ↔ GateOne SCAR Bridge

## Component boundaries

| Component | Location | Responsibility |
|---|---|---|
| Numeric hash-chain ledger | `ulpa.HashChainLedger` | Append-only BLAKE3 chain of allowlisted invocation metrics |
| Runtime recorder | `ulpa.ProviderInvocationRecorder` | Records metadata around actual provider calls |
| Signed SCAR ledger | GateOne `SCARLedger` / `PersistentSCARLedger` | Device-owned signed audit events |
| Independent verifier | Device/GateOne integration | Verifies the exact returned SCAR event and signature |

## Required sequence

1. The serving adapter invokes the real provider through `ProviderInvocationRecorder`.
2. ULPA validates the metadata-only `AuditEvent` and appends it to the BLAKE3-only `HashChainLedger`.
3. If a signed SCAR sink is configured, ULPA requires an independent `scar_verifier` callback.
4. The sink appends the allowlisted numeric event.
5. The verifier validates the exact event returned by the sink against the configured trust root.
6. Only a verifier result that is exactly boolean `True` produces `AttestationStatus.VERIFIED`.

A truthy `signature` field, non-empty signature string, event hash, or successful append is not cryptographic verification. If the sink exists but no verifier is configured, the status is `BLOCKED` and the append is withheld. If no sink exists, the status is `NOT_RUN`.

## Device-side wiring

The device integration must provide both the private-key-backed sink and an independent verifier. Keep all private key material inside the device-owned private vault/HSM; this package accepts only object handles/callbacks and never accepts key bytes.

```python
from ulpa import HashChainLedger, ProviderInvocationRecorder
from ulpa.attestation import try_load_gateone_persistent_ledger

# Construct RootOfTrust from device key handles. Do not load/export key bytes here.
# The device integration constructs these using its installed GateOne API:
# - root_of_trust: device key handle; private key bytes never enter ULPA
# - sink: PersistentSCARLedger bound to that RootOfTrust
# - verify_scar_event: callback that verifies the exact returned event against
#   the same independently configured trust root and returns literal True/False
#
# The GateOne verifier import/API is intentionally not guessed here.
recorder = ProviderInvocationRecorder(
    HashChainLedger("scar/scar.jsonl"),
    scar_sink=sink,
    scar_verifier=verify_scar_event if sink is not None else None,
)
```

The import path and verifier function above are an integration contract illustration, not evidence that the target GateOne package exports that exact symbol. Confirm the installed GateOne API before enabling this adapter. If the integration cannot provide an independent verifier, signed attestation remains BLOCKED/NOT_RUN; do not substitute a test double.

## Status matrix

| Gate | Status from this repository |
|---|---|
| ULPA event schema and numeric-only allowlist | Implemented |
| Local hash-chain integrity | Implemented; exercised by repository tests |
| Runtime recorder boundary | Implemented; provider calls still require serving-layer wiring |
| Signed SCAR append | Conditional on device GateOne installation and RootOfTrust |
| Independent signature verification | Required callback; not provided by this repository |
| ML-DSA-87 SCAR event signature | NOT IMPLEMENTED in the inspected sink; authorization-receipt path is separate |
| Live provider instrumentation | Not connected by this repository |
| Production cryptographic attestation | NOT_RUN until device integration executes against real keys and verifier |

Unit tests in this repository validate state transitions and fail-closed behavior. They do not validate ML-DSA, ED25519, GateOne key custody, or a live provider.


## Hash profile and signature boundary

- ULPA invocation and identity-financial application ledgers use BLAKE3 only. Non-BLAKE3 records are rejected; there is no SHA-256 application-ledger fallback.
- GateOne SCAR event-chain appends must report `BLAKE3-512`; historical SHA3-512 remains read/verify-only in GateOne and cannot satisfy a new append.
- The inspected GateOne SCAR event signer is Ed25519. ML-DSA-87 authorization receipts are a separate mechanism. **ML-DSA-87 primary plus Ed25519 companion SCAR event signing is not yet implemented or verified.**
- SHA-256 remains permitted only for GitHub Actions/workflow-job and Git object/build provenance checks, not ULPA application data or chains.
