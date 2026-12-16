# OpenAI project-key live smoke

The `.github/workflows/openai-live-smoke.yml` workflow performs a read-only review of a bounded, secret-scanned pull-request diff through the OpenAI Responses API.

## Required repository configuration

- Actions secret: `OPENAI_PROJ_KEY`
- Optional Actions variable: `OPENAI_REVIEW_MODEL` (defaults to `gpt-6.3-astra` when unset).

The secret is passed only as `REVIEW_API_KEY` to the provider adapter. It is not printed, persisted, or placed in command-line arguments. The adapter sends `store: false` with the Responses API request.

## Execution

- A push to the dedicated smoke branch runs the current PR #19 review.
- A manual dispatch accepts an existing same-repository PR number and its exact trusted base commit SHA.
- Fork PRs must not be targeted by this workflow.
- The bounded diff preparation step blocks binary changes, oversized diffs, and probable credentials/private keys.
- The OpenAI review step records returned token counts when available. It does not claim billed cost unless the provider returns that evidence.

## Evidence boundary

A successful workflow run proves that the configured project credential authenticated a live request for the selected model and that the provider returned a completed review response. It does not prove production authorization, ledger integration, cryptographic validation, or deployment readiness.
