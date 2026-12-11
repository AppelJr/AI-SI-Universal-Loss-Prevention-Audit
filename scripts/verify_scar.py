from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ulpa.ledger import HashChainLedger, LedgerVerificationError


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify an ULPA SCAR hash-chain ledger.")
    parser.add_argument("--ledger", type=Path, default=Path("scar/scar.jsonl"))
    args = parser.parse_args()

    if not args.ledger.exists():
        print(f"SCAR_ATTESTATION=NOT_RUN (no ledger at {args.ledger})")
        return 0

    ledger = HashChainLedger(args.ledger)
    verification = ledger.verify()
    if not verification.valid:
        print("SCAR_CHAIN=FAIL", file=sys.stderr)
        for error in verification.errors:
            print(error, file=sys.stderr)
        return 1

    try:
        report = ledger.verified_model_comparison()
    except LedgerVerificationError as exc:
        print(f"SCAR_CHAIN=FAIL ({exc})", file=sys.stderr)
        return 1

    print(f"SCAR_CHAIN=PASS entries={verification.entries} head={verification.head_hash}")
    print(f"SCAR_VERIFIED_INVOCATIONS={sum(m['verified_invocations'] for m in report['models'])}")
    print(f"SCAR_EXCLUDED_EVENTS={report['excluded_events']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
