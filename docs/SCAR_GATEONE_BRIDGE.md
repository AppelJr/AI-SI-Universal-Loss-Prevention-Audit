# ULPA ↔ GateOne SCAR Bridge

## Component boundaries

| Component | Location | Responsibility |
|---|---|---|
| Numeric hash-chain ledger | `ulpa.HashChainLedger` | Append-only SHA-256 chain of allowlisted invocation metrics |
| Runtime recorder | `ulpa.ProviderInvocationRecorder` | Records metadata around actual provider calls |
| Signed SCAR ledger | GateOne `SCARLedger` / `PersistentSCARLedger` | Device-owned signed audit events; new event-chain hashes are BLAKE3-512, legacy SHA3-512 records are read/verified only; current event signer is Ed25519 |
| Independent verifier | Device/GateOne integration | Verifies the exact returned SCAR event and signature |

## Required sequence

1. The serving adapter invokes the real provider through `ProviderInvocationRecorder`.
2. ULPA validates the metadata-only `AuditEvent` and appends it to its separate SHA-256 `HashChainLedger`.
3. If a signed SCAR sink is configured, ULPA requires an independent `scar_verifier` callback.
4. The sink appends the allowlisted numeric event under the GateOne BLAKE3-512 SCAR event-chain profile.
5. The verifier validates the exact returned event and its current Ed25519 signature against the configured trust root.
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

The import path and verifier function above are an integration contract illustration, not evidence that the target GateOne package exports that exact symbol. Confirm the installed GateOne API before enabling this adapter. New GateOne SCAR appends must return `hash_algorithm == BLAKE3-512`; historical SHA3-512 entries remain read/verify-only and are never rewritten. If the integration cannot provide an independent verifier, signed attestation remains BLOCKED/NOT_RUN; do not substitute a test double.

## Status matrix

| Gate | Status from this repository |
|---|---|
| ULPA event schema and numeric-only allowlist | Implemented |
| Local hash-chain integrity | Implemented; exercised by repository tests |
| Runtime recorder boundary | Implemented; provider calls still require serving-layer wiring |
| Signed SCAR append | Conditional on device GateOne installation and RootOfTrust |
| Independent signature verification | Required callback; not provided by this repository |
| GateOne authorization receipt ML-DSA-87 verification | Separate authorization-receipt path; must be wired to the actual GateOne verifier and trust root |
| Live provider instrumentation | Not connected by this repository |
| SCAR event signature profile | Ed25519 in the inspected GateOne RootOfTrust implementation; no ML-DSA SCAR event signature or dual-sign claim |
| Production cryptographic attestation | NOT_RUN until device integration executes against real keys and verifier |

Unit tests in this repository validate state transitions and fail-closed behavior. They do not validate ML-DSA, ED25519, GateOne key custody, or a live provider.


## Hash-profile separation

- GateOne SCAR event-chain hashes: BLAKE3-512 for new events; legacy SHA3-512 is accepted only for historical verification.
- GateOne SCAR event signatures: Ed25519 in the inspected implementation. ML-DSA-87 is used by the separate GateOne authorization-receipt profile; it is not currently a SCAR event signer.
- GitSovereign repository-operation integrity ledger: BLAKE3-512, integrity-only and unsigned.
- ULPA invocation/accounting ledger: SHA-256, separate from SCAR. It is not a replacement or continuation of the GateOne SCAR chain.
