# Four-provider PR review council

## Scope and authority

This workflow performs independent, read-only reviews of a pull-request diff. It does not post PR comments or reviews, approve, request changes, merge, push, deploy, or alter repository state. Findings and per-call usage metadata are written to the corresponding GitHub Actions job summary only. The four lanes are OpenAI, Anthropic, xAI/Grok, and Duck. Duck is deliberately BLOCKED until an owner-verified DuckAI endpoint and request contract exist; no Duck request is sent.

The workflow uses `pull_request_target` so the workflow and helper scripts execute from the trusted default branch, not from the PR head. GitHub will not execute this newly added workflow on its own pull request until the workflow is present on the default branch; therefore PR #17 itself has no provider-council run unless the owner merges it. No merge is performed by this change. It never checks out or executes PR code; it fetches the PR head only as Git objects and reads the diff. It grants only contents: read and pull-requests: read. Provider credentials are scoped to the individual provider invocation step and are conditionally withheld from fork PRs. Fork PRs are explicitly reported as BLOCKED before any provider request.

## Diff safety

Each lane bootstraps the trusted default-branch commit using SHA-256 Git, fetches the PR base commit if it is not already present, fetches the PR head ref as Git objects, and computes the actual base-to-head diff. No PR-head file or script is executed. The diff is rejected before any provider call if it is empty, contains binary changes, exceeds 180,000 bytes, or matches the credential/private-key denylist. No full repository archive or conversation history is sent. The diff is submitted only to the provider for that lane.

## Required GitHub configuration

Repository Actions secrets:

| Secret | Lane | Purpose |
|---|---|---|
| OPENAI_PROJ_KEY | OpenAI | Project API key for one review request |
| ANTHROPIC_API_KEY | Anthropic | Anthropic API key for one review request |
| XAI_API_KEY | xAI | xAI API key for one review request |

Repository Actions variables:

| Variable | Purpose |
|---|---|
| OPENAI_REVIEW_MODEL | Exact API model ID approved for code review |
| ANTHROPIC_REVIEW_MODEL | Exact API model ID approved for code review |
| XAI_REVIEW_MODEL | Exact API model ID approved for code review |

Model IDs are deliberately not guessed or silently aliased. An unset model variable blocks that lane. A configured secret name does not prove that the secret value is valid, that a request succeeded, or that billing is reconciled.

The Copilot cloud-agent secret store is separate from Actions repository secrets. A secret shown in both surfaces is not proof that the values or permissions are identical.

## Usage and billing evidence boundary

The review script records input/output token counts returned by the individual provider response when present. Missing fields remain UNKNOWN. It does not estimate token counts from text length.

- OpenAI Responses returns per-request token usage. The project key used for inference is not an organization Admin API key and does not establish historical organization-wide spend.
- Anthropic Messages returns per-request token usage. Organization-level usage/cost reporting requires an eligible Admin/Analytics credential and the usage/cost reporting API.
- xAI Responses may return cost_in_usd_ticks; the workflow records the raw integer only and does not convert it to USD without an authoritative unit definition and reconciliation rule.
- No list-price estimate is reported as billed expenditure.
- No review-lane token count is promoted to a billed-cost figure.

For organization-wide reconciliation, use a separately provisioned read-only OpenAI Admin API key with Usage API read access (OPENAI_ADMIN_KEY) and an eligible Anthropic analytics/admin credential (ANTHROPIC_ADMIN_KEY). Those credentials are not interchangeable with inference project keys and must never be printed, pasted into chat, or committed. xAI historical totals require the team's authoritative console/billing export unless a documented reporting API is separately verified. Duck billing remains unavailable until its provider endpoint and billing evidence contract are verified.

## Result semantics

- PASS: provider request completed and a non-empty review was returned.
- FAIL: malformed response, provider error, transport error, or missing review text.
- BLOCKED: secret/model configuration missing, unsafe diff, or Duck endpoint unavailable.
- NOT_RUN: workflow/job did not execute or did not produce a lane status.

The aggregate job fails unless all four lane statuses are PASS. Because Duck is intentionally blocked, the council remains visibly incomplete; no green overall result is possible while Duck is blocked or another lane is unavailable.

This workflow is a code-review council, not the ULPA production provider-verification adapter. It does not verify historical invocations, provider billing exports, discarded tokens, retry waste, or production savings. Those remain governed by the ULPA evidence contracts and independent reconciliation gates.
