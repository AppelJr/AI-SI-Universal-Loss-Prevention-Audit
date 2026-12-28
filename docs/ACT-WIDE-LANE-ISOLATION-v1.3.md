# Act-Wide Lane Isolation v1.3

## Enforcement model

PostgreSQL is the enforcement boundary. A usage draw is valid only when its account, lane, provider, unit, meter, and meter epoch match both its operation and its meter. Independent foreign keys are not sufficient: migrations 002 add composite foreign keys from `usage_draw` to the complete operation identity and to the complete meter identity.

The operation's account, lane, provider, unit, meter, epoch, and idempotency key are immutable after creation. A provider handoff creates a new operation; it does not rewrite a queued or retrying operation's provider identity.

## Migration order

Apply these migrations in numeric order, each as one PostgreSQL transaction:

1. `migrations/001_lane_isolation_base.sql`
2. `migrations/002_lane_identity_enforcement.sql`
3. `migrations/003_retry_handoff_containment.sql`
4. `migrations/004_verified_owner_authorization.sql`

Migration 002 first copies legacy usage-draw rows whose identity differs from the operation or meter into `usage_draw_quarantine`, emits a `LEGACY_USAGE_DRAW_QUARANTINED` SCAR event, and removes those rows from the active draw table. It then adds the composite constraints. The PostgreSQL integration test writes a mismatched legacy draw before migration 002, applies the migration, and proves the old draw is quarantined and a new mismatched draw is rejected.

Do not run only migration 001 in an application environment. It is the explicit pre-enforcement schema used to stage the migration; 002 and 003 complete the enforcement surface.

## Debit and evidence transaction

Application code calls `ulpa_lane.draw_usage(operation_id, request_key, amount, event_id)`. The SECURITY DEFINER function:

- locks the operation and its pinned meter;
- rejects non-eligible operation states and inactive meters;
- checks the meter's own unit and available grant;
- serializes competing debits with `SELECT ... FOR UPDATE`;
- increments the meter, inserts the draw, and inserts its SCAR event in the same transaction;
- returns the original draw for an identical idempotent replay and rejects key reuse with changed identity or amount.

If draw insertion or SCAR insertion fails, PostgreSQL rolls back the meter increment and draw. The SCAR table rejects UPDATE and DELETE. PUBLIC cannot execute the debit function or directly mutate meter/draw/SCAR tables. When role `ulpa_app` exists at migration time, it receives read access and procedure execution, but no direct meter or draw writes.

## Units and provider handoff

Cold-start grant floors are independent and non-convertible: 100 tokens or 10 compute-seconds. These are minimum meter grants, not a conversion ratio or a cross-unit balance.

A normal provider handoff does not copy residual allowance. The destination provider needs its own active meter and grant. `transfer_allowance` is the explicit same-account, same-lane, same-unit transfer path; it debits the source grant, credits the destination grant, and records the authorization reference and SCAR event transactionally. The original text-reference transfer and queue-release entry points are revoked from the application role by migration 004. The replacement entry points require a single-use, unexpired, exact-scope ACCEPT registered in `verified_owner_authorization`. The trusted key registry must contain both an active ML-DSA-87 primary key and an active Ed25519 companion key for the same owner identity. The database enforces scope, key identity/algorithm, expiry, replay prevention, and atomic consumption. It does not itself perform signature verification: only the separately provisioned `ulpa_owner_verifier` principal may insert verified authorization rows, and that verifier must validate both signatures against the trusted keys before insertion. If the verifier role, trusted keys, or verified authorization row is absent, the operation fails closed.

## Retry and containment

`schedule_retry` changes only attempt count, state, and retry timestamp. It preserves operation identity. A supplied Retry-After timestamp is honored; when absent, the function uses a thirty-second fallback. `max_attempts` bounds retries.

When a scheduler detects a cross-lane attempt, it must call `report_cross_lane_attempt` with the operation, attempted meter, unique incident key, and metadata-only evidence. The database suspends the operation's pinned meter, writes a SEV1 SCAR event, and inserts one idempotent alert-outbox row. The outbox is a durable delivery handoff; an independent owner-notification dispatcher and delivery receipt are not implemented by these migrations. Queue release requires the same verified single-use owner authorization contract, scoped to the exact operation, account, lane, provider, and unit. A reference string alone is never sufficient.

## Verification

`tests/test_lane_isolation_postgres.py` uses psycopg and a real PostgreSQL service. It attacks the schema directly and covers:

- cross-lane, wrong-provider, wrong-unit, and wrong-meter composite-FK rejection;
- legacy mismatched draw quarantine and post-migration replay rejection;
- atomic rollback when SCAR insertion fails;
- idempotent debit and changed-amount rejection;
- concurrent overspend prevention;
- unit-specific cold-start floors;
- retry timestamp fallback and operation identity pinning;
- explicit same-unit provider transfer and SCAR receipt;
- idempotent SEV1 suspension and alert-outbox insertion;
- application-role denial of direct meter/draw writes;
- queue release authorization.

Run locally after installing `requirements-lane-isolation.txt` and starting PostgreSQL:

```sh
ULPA_TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/ulpa_test \
  PYTHONPATH=src python -m unittest tests.test_lane_isolation_postgres -v
```

The GitHub Actions test job provisions PostgreSQL 16 and runs the complete suite. A committed migration or a passing unit suite alone is not production certification. Scheduler wiring, cryptographic owner-authorization verification for transfer/release, and actual independent owner-alert delivery remain separate integration gates.


## Owner authorization and SCAR system-event provenance (migration 004)

Migration 004 is mandatory. Do not admit application traffic after 003 and before 004.

- Provider allowance transfer and queue release consume a verified, unexpired, single-use owner ACCEPT whose scope exactly matches the requested action.
- The trusted key registry requires an ML-DSA-87 primary key and an Ed25519 companion key bound to the same configured owner identity.
- The external verifier must validate both detached signatures and provenance before inserting the authorization record using the separately provisioned `ulpa_owner_verifier` database role. The migration does not claim to implement or execute that cryptographic verifier.
- The `ulpa_owner_admin` role provisions trusted public-key identities. No key, identity, allocation, or authorization is seeded by migration.
- The application role receives SELECT-only access to the dashboard evidence relations, cannot write the trusted-key or authorization tables, and cannot call the legacy text-reference authorization functions. The default Studio database login `sovereignty` also receives SELECT-only access for the owner-scoped read API.
- Authorization consumption and the corresponding transfer/release occur in one database transaction. Replays, expired decisions, inactive keys, mismatched scopes, or absent verifier provisioning fail closed.
- SCAR events now distinguish a real provider operation (`operation_id`) from a system-originated event (`system_event_id`). No all-zero synthetic operation UUID is valid provenance.
- Creator identity, authorizer identity, and provenance reference remain separate fields.

