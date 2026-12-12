# ULPA ↔ GateOne SCAR Bridge

## Component boundaries

| Component | Location | Responsibility |
|---|---|---|
| Numeric hash-chain ledger | `ulpa.HashChainLedger` | Append-only SHA-256 chain of allowlisted invocation metrics |
| Runtime recorder | `ulpa.ProviderInvocationRecorder` | Records metadata around actual provider calls |
| Signed SCAR ledger | GateOne `SCARLedger` / `PersistentSCARLedger` | Device-owned signed audit events |
| Independent verifier | Device/GateOne integration | Verifies the exact returned SCAR event and signature |

## Required sequence

1. The serving adapter invokes the real provider through `ProviderInvocationRecorder`.
2. ULPA validates the metadata-only `AuditEvent` and appends it to `HashChainLedger`.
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
from sovereignty_core.identity.root_of_trust import RootOfTrust
from sovereignty_core.audit.verification import verify_persistent_scar_event

root = RootOfTrust(...)
sink = try_load_gateone_persistent_ledger(
    identity_id="device-identity",
    storage_path="/var/scar/ulpa-attestation.jsonl",
    root_of_trust=root,
)

# Bind this callback to GateOne's real trust-root-backed verifier API.
def verify_scar_event(event):
    return verify_persistent_scar_event(event, root_of_trust=root) is True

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
| ML-DSA-87 verification | Must be wired to the actual GateOne verifier and trust root |
| Live provider instrumentation | Not connected by this repository |
| Production cryptographic attestation | NOT_RUN until device integration executes against real keys and verifier |

Unit tests in this repository validate state transitions and fail-closed behavior. They do not validate ML-DSA, ED25519, GateOne key custody, or a live provider.
