# OpenAI project-key live smoke

The `.github/workflows/openai-live-smoke.yml` workflow performs a read-only review of a bounded, secret-scanned pull-request diff through the OpenAI Responses API.

## Required repository configuration

- Actions secret: `OPENAI_PROJ_KEY`
- Optional Actions variable: `OPENAI_REVIEW_MODEL` (defaults to `gpt-6.3-astra` when unset).

The secret is passed only as `REVIEW_API_KEY` to the provider adapter. It is not printed, persisted, or placed in command-line arguments. The adapter sends `store: false` with the Responses API request.

## Execution

- A manual dispatch accepts an existing same-repository PR number and its exact trusted base commit SHA. The live API call is intentionally manual so blocked requests are not retried on every source push.
- Fork PRs must not be targeted by this workflow.
- The bounded diff preparation step blocks binary changes, oversized diffs, and probable credentials/private keys.
- The OpenAI review step records returned token counts when available. It does not claim billed cost unless the provider returns that evidence.

## Evidence boundary

A successful workflow run proves that the configured project credential authenticated a live request for the selected model and that the provider returned a completed review response. It does not prove production authorization, ledger integration, cryptographic validation, or deployment readiness.

## Network authorization

OpenAI API IP allowlisting is independent of key validity. A request from an unlisted address returns HTTP 401 with `ip_not_authorized`, even when the API key itself is valid. The adapter records this as `BLOCKED`, not an invalid-key failure.

Standard GitHub-hosted runners use dynamically assigned shared IP addresses. Do not add the broad published GitHub Actions address ranges to a sensitive project allowlist as a routine workaround. Prefer a self-hosted runner with a stable egress address already authorized by the OpenAI project, or a GitHub larger runner with a dedicated static IP range where the account plan supports it. The OpenAI API allowlist supports up to 50 IP addresses or CIDR ranges; allowlist updates may take up to 15 minutes to propagate.

## Fixed-egress runner configuration

The optional repository variable `OPENAI_RUNNER_LABELS` selects the OpenAI job runner as a JSON string array. It defaults to `["ubuntu-latest"]`. For a controlled self-hosted runner with a stable, OpenAI-allowlisted egress IP, register labels such as `self-hosted`, `linux`, `x64`, and `openai-egress`, then set:

```json
["self-hosted", "linux", "x64", "openai-egress"]
```

The four-provider pull-request workflow skips the OpenAI job for fork PRs before runner allocation. The manual smoke workflow does not run on pull-request events. Do not attach an unrestricted self-hosted runner to arbitrary fork-PR workflows.
