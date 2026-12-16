# Phase C — Council SCAR Sub-Record Chaining

**Execution boundary:** playground lane only. This package is proposal code and is not connected to or authorized for the production ledger.

Specification target: `../council_scar_spec/SUBRECORD_CHAINING_SPEC.md`.

## Enforced contract

- One sub-record per model action, not one record per model list.
- Mandatory company, model, lane, capability, event type, UTC timestamp, and local timestamp tags at emit.
- `reasoning_output` required on model lanes (`council`, `judge`, `router`); an explicit `reasoning_truncated=True` records truncation instead of fabricating missing text.
- Separate `how_det` and `how_rep` fields.
- SHA3-512 chain with `prev_sub_hash` linkage and canonical JSON serialization.
- `verify_chain` recomputes record hashes and fails closed on tampering, broken links, invalid tags, or missing model-lane reasoning.

## Cryptographic dependencies

Install the root `requirements.txt`. The dependency mapping is:

| Requirement | Purpose |
|---|---|
| `cryptography` | Classical cryptographic primitives and X.509 support |
| `python-jose[cryptography]` | JOSE/JWT with the cryptography backend |
| `argon2-cffi` | Argon2id password hashing |
| `blake3` | BLAKE3 hashing where explicitly required by other contracts |
| `pqcrypto` | ML-KEM (FIPS 203), ML-DSA (FIPS 204), SLH-DSA (FIPS 205) bindings |
| `liboqs-python` | Open Quantum Safe bindings through `oqs`; native liboqs build/runtime prerequisite |

ML-KEM, ML-DSA, and SLH-DSA are algorithm standards, not separate Python package names. `pqcrypto` and `liboqs-python` are implementation bindings. Their presence in requirements does not establish that a particular algorithm is enabled, validated, or production-approved. liboqs is a prototyping/evaluation library; production cryptographic approval requires separate algorithm/provider validation and independent review.

## Run

From the repository root:

```sh
python -m pip install -r requirements.txt
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Status

| Item | Value |
|---|---|
| Implementation | Playground package |
| Production | NOT AUTHORIZED until explicit ACCEPT and separate deployment authorization |
| Production ledger integration | NOT PERFORMED |
| Independent cryptographic validation | NOT_RUN |
