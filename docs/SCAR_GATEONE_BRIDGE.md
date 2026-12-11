# ULPA \u2194 Gateone SCAR Bridge

## What exists where

| Component | Location | Role |
|-----------|----------|------|
| Numeric hash-chain ledger | `ulpa.HashChainLedger` | Append-only SHA-256 chain of allowlisted invocation metrics |
| Runtime recorder | `ulpa.ProviderInvocationRecorder` | Wraps real provider calls; never stores content |
| Signed SCAR ledger | `sovereignty_core.audit.scar.SCARLedger` (gateone) | Device-signed, SHA3-512, Merkle |
| Durable journal | `sovereignty_core.audit.persistent_scar.PersistentSCARLedger` | Crash-durable signed JSONL |
| ML-DSA-87 verify | `gateone.verifier.pqc.MLDSA87Verifier` | Verify-only via local liboqs |

## Connection contract

1. ULPA records numeric events in `HashChainLedger`.
2. After each successful hash-chain append, `ProviderInvocationRecorder` optionally calls `attest_numeric_event(scar_sink, entry)`.
3. `scar_sink` must implement `append_event(...)` matching gateone `SCARLedger`.
4. No sink configured \u2192 `AttestationStatus.NOT_RUN`.
5. Sink raises or returns unsigned event \u2192 `FAILED`.
6. Only a real signature from the sink yields `VERIFIED`.

## Device-side wiring (production)

```python
from ulpa import HashChainLedger, ProviderInvocationRecorder
from ulpa.attestation import try_load_gateone_persistent_ledger

# RootOfTrust and keys stay on device. Never commit private keys.
from sovereignty_core.identity.root_of_trust import RootOfTrust  # device path

root = RootOfTrust(...)  # constructed from device key material only
sink = try_load_gateone_persistent_ledger(
    identity_id="device-identity",
    storage_path="/var/scar/ulpa-attestation.jsonl",
    root_of_trust=root,
)
ledger = HashChainLedger("scar/scar.jsonl")
recorder = ProviderInvocationRecorder(ledger, scar_sink=sink)
```

If `gateone` / `sovereignty_core` is not installed, `try_load_gateone_persistent_ledger` returns `None` and attestation stays `NOT_RUN`.

## Gates (honest status)

| Gate | Status |
|------|--------|
| Hash-chain integrity | Implemented + tested in this repo |
| Runtime recorder | Implemented |
| Signed SCAR append | Requires gateone + device RootOfTrust |
| ML-DSA verification | gateone `MLDSA87Verifier` (verify-only) |
| Live provider instrumentation | Separate serving-repo gate |
| Leaderboard eligibility | Verified + signed events only |

No unit-test green converts a missing signature into PASS.
