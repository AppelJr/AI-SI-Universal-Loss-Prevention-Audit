# ULPA GitHub Actions runner rotation

## Scope

This mechanism routes the `Sovereign_CI.yml` and `tests.yml` workflows. The repository currently has no CD/release-delivery workflow, so no deployment pipeline is created or represented as covered.

The router runs on `ubuntu-latest` as a small control-plane job, then selects the execution pool for the workload job. GitHub does not support moving an already queued job between runner pools. A detected usage-limit failure therefore starts one bounded replacement workflow run; it does not mutate the original run.

## Configuration

Configure these repository or organization variables:

- `ULPA_RUNNER_POOLS`: JSON array of pools. Example:

  ```json
  [
    {"name":"linux-self-hosted","kind":"self-hosted","labels":["self-hosted","linux","x64"]},
    {"name":"ubuntu-latest","kind":"hosted","labels":["ubuntu-latest"]},
    {"name":"ubuntu-24.04-arm","kind":"hosted","labels":["ubuntu-24.04-arm"]}
  ]
  ```

  Self-hosted pools are prioritized automatically. Hosted pools retain their configured order. If unset, only `ubuntu-latest` is configured; no alternate pool is invented.
- `ULPA_BILLING_ACCOUNT`: GitHub user or organization login whose account usage is being measured.
- `ULPA_BILLING_SCOPE`: `user` or `org` (defaults to `user`).
- `ACTIONS_MINUTE_LIMIT`: the account's actual monthly Actions-minute limit. Do not populate it with a guessed value.

Configure these repository secrets:

- `ULPA_RUNNER_TOKEN`: fine-grained token with repository **Administration: read** permission, used only to identify online, idle self-hosted runners.
- `ULPA_BILLING_TOKEN`: token with **Plan: read** permission for the selected billing account, used only to read account usage.

If billing access or an explicit minute limit is unavailable, the event records billing evidence as `UNVERIFIABLE`; the router does not fabricate usage or utilization. Usage-limit-reached recovery can still select a configured fallback. If runner inventory cannot be read, self-hosted pools are not treated as available.

## Selection and recovery

- Existing online, idle self-hosted pools are preferred.
- Hosted pools are considered in configured order.
- At or above eighty percent of the configured monthly Actions-minute limit, new hosted dispatches move to the next configured hosted pool. An available self-hosted pool remains preferred because it does not consume GitHub-hosted minutes.
- A detected usage-limit failure triggers one replacement dispatch using the next available pool after the failed pool.
- A replacement run is marked `rotation=1`; a second recovery dispatch is refused to prevent loops.
- Billing usage is queried for the current UTC calendar month on every dispatch. A new cycle therefore starts from that month's cumulative usage and returns to the primary available pool while below threshold.

## Evidence and privacy

Each routing decision emits `runner-rotation-event.json` with timestamp, billing cycle, trigger reason, source/destination pool, usage/limit when verified, and evidence status. The artifact is retained for ninety days. It contains no token, secret, key, environment dump, prompt, or provider content.

The artifact is a structured operational receipt, **not** a SCAR event or cryptographic attestation. It does not make a workload's result `PASS`; only the workload's own checks and independent evidence can establish that status.

## Regression coverage

`tests/test_runner_rotation.py` exercises usage-limit recovery, the eighty-percent threshold, self-hosted priority, month-cycle reset behavior, unavailable fallback handling, explicit minute-unit accounting, and secret-free structured receipts.
