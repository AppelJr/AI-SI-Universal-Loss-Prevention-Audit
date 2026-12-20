# Four-lane PR review and web-research council

## Scope and authority

This workflow performs independent, read-only reviews of a pull-request diff. It does not post PR comments or reviews, approve, request changes, merge, push, deploy, or alter repository state. Findings and per-call usage metadata are written to the corresponding GitHub Actions job summary only. The four lanes are OpenAI review, Anthropic review, xAI/Grok review, and DuckDuckGo web research. The three inference lanes share a normalized internal request/result contract while retaining provider-specific wire adapters: OpenAI Responses, Anthropic Messages, and xAI Responses. OpenAPI specifications describe provider HTTP contracts; they do not imply identical request/response schemas. Duck is an external research lane, not an LLM reviewer: it searches public DuckDuckGo HTML results for dependency advisories and security-control documentation. It does not use Duck.ai chat or an undocumented/private endpoint.

The council is split across two workflows to avoid `pull_request_target`. `provider-council.yml` is an unprivileged `pull_request` signal workflow: it has no provider secrets, performs no checkout, and executes no PR-controlled scripts. `provider-council-trusted.yml` listens for completion of the specifically named signal workflow through `workflow_run`; GitHub loads this privileged workflow from the default branch. The trusted workflow validates the originating event, successful signal conclusion, repository, associated PR, and head SHA before processing. It bootstraps trusted default-branch code, fetches PR changes only as Git objects, and never checks out or executes PR-head files. Permissions remain read-only (`contents: read`, `pull-requests: read`). LLM provider credentials are scoped to individual provider invocation steps. Fork-originated diffs are eligible for provider review only inside the trusted `workflow_run` workflow, which executes default-branch code, fetches the PR diff as inert Git data, never checks out or executes PR-head files, and passes the diff through the size/binary/secret scanner before the API call. The provider adapter independently rejects fork calls unless `ULPA_TRUSTED_REVIEW_CONTEXT=workflow_run`; setting that variable in an unprivileged pull-request workflow does not grant access to secrets. The Duck research lane uses no API secret. Fork diffs may be researched by Duck because it receives only sanitized dependency identifiers and security-control categories, never source hunks or file contents. The trusted workflow becomes active only after this change is present on the default branch; no repository-wide Actions policy change is required.

## Diff safety

Each lane bootstraps the trusted default-branch commit using SHA-256 Git, fetches the PR base commit if it is not already present, fetches the PR head ref as Git objects, and computes the actual base-to-head diff. No PR-head file or script is executed. The diff is rejected before any provider call if it is empty, contains binary changes, exceeds 180,000 bytes, or matches the credential/private-key denylist. No full repository archive or conversation history is sent. The diff is submitted only to the three LLM providers. The Duck lane derives limited search terms from changed dependency names and security-control indicators; it does not transmit source-code hunks or full file contents to DuckDuckGo.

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

OpenAI and xAI use their documented Responses endpoints. Anthropic uses its native Messages endpoint; its OpenAI-SDK compatibility mode is documented as a testing/comparison layer and is not selected for this production-oriented adapter. Model IDs are deliberately not guessed or silently aliased. An unset model variable blocks that lane. A configured secret name does not prove that the secret value is valid, that a request succeeded, or that billing is reconciled.

The Copilot cloud-agent secret store is separate from Actions repository secrets. A secret shown in both surfaces is not proof that the values or permissions are identical.

## Duck web-research lane

The Duck lane uses DuckDuckGo's documented non-JavaScript HTML search experience (`https://html.duckduckgo.com/html/`) rather than an undocumented Duck.ai chat endpoint. DuckDuckGo documents HTML and Lite as non-JavaScript search versions. Searches are limited to five queries, with at most five result links per query. The lane reports actual request and result counts. It records no LLM token usage and no billed cost because those values are not returned by this search workflow. A successful search means only that the web-research step completed; it is not a code-review pass, vulnerability confirmation, or security clearance. Search results must be independently inspected.

The search terms are derived from changed dependency identifiers and coarse security-control indicators. Source-code hunks, secrets, prompts, and full repository contents are not sent to DuckDuckGo.

## Usage and billing evidence boundary

The review script records input/output token counts returned by the individual provider response when present. Missing fields remain UNKNOWN. It does not estimate token counts from text length.

- OpenAI Responses returns per-request token usage. The project key used for inference is not an organization Admin API key and does not establish historical organization-wide spend.
- Anthropic Messages returns per-request token usage. Organization-level usage/cost reporting requires an eligible Admin/Analytics credential and the usage/cost reporting API.
- xAI Responses may return cost_in_usd_ticks; the workflow records the raw integer only and does not convert it to USD without an authoritative unit definition and reconciliation rule.
- No list-price estimate is reported as billed expenditure.
- No review-lane token count is promoted to a billed-cost figure.

For organization-wide reconciliation, use a separately provisioned read-only OpenAI Admin API key with Usage API read access (OPENAI_ADMIN_KEY) and an eligible Anthropic analytics/admin credential (ANTHROPIC_ADMIN_KEY). Those credentials are not interchangeable with inference project keys and must never be printed, pasted into chat, or committed. xAI historical totals require the team's authoritative console/billing export unless a documented reporting API is separately verified. Duck web search returns no per-request token or billed-cost accounting in this lane; both remain NOT_APPLICABLE / NOT_RETURNED, not zero.

## Live provider-call remediation

A provider job marked successful by GitHub Actions may still have a BLOCKED lane status because the adapter uses `continue-on-error` to preserve the aggregate report. Inspect the explicit lane status and step summary, not only the job conclusion.

Observed live run for PR #25 (December 20, 2026):
- OpenAI credential injection succeeded and the request reached the OpenAI Responses endpoint, but the provider returned HTTP 401 `ip_not_authorized`. The request ID was recorded in the run log. This is an egress-IP allowlist rejection, not an absent API key. The current runner resolved to `ubuntu-latest`; use a self-hosted runner with a stable egress IP already authorized for the project key, then set `OPENAI_RUNNER_LABELS` to that runner's labels. Do not weaken or remove the key's IP restriction merely to make CI pass.
- Anthropic and xAI were not invoked: their `REVIEW_API_KEY` and `REVIEW_MODEL` values were empty in the trusted job. Configure repository Actions secrets `ANTHROPIC_API_KEY` and `XAI_API_KEY`, plus exact model variables `ANTHROPIC_REVIEW_MODEL` and `XAI_REVIEW_MODEL`. Never paste secret values into a PR, issue, workflow log, or chat.
- The Duck research lane failed independently with a transport `RuntimeError`; this is not an LLM provider credential failure.

The branch implementation now passes all three LLM secret references only inside their respective trusted invocation steps and allows fork-originated diffs only through the `workflow_run` trust boundary. Because GitHub loads the privileged `workflow_run` definition from the default branch, that fork-policy change is not active until the PR is merged. A successful provider call is not claimed by this documentation.

## Result semantics

- PASS (LLM lanes): provider request completed and a non-empty review was returned.
- PASS (Duck lane): DuckDuckGo search completed and its source list was recorded; this is research completion, not an AI code-review conclusion.
- FAIL: malformed response, provider error, transport error, or missing review text.
- BLOCKED: secret/model configuration missing, unsafe diff, or an untrusted fork execution context.
- NOT_RUN: workflow/job did not execute or did not produce a lane status.

The aggregate job fails unless all four lane statuses are PASS. Duck's PASS means web research completed, not that Duck.ai reviewed the code. The three model reviewers remain independent of Duck's research findings.

This workflow is a code-review council, not the ULPA production provider-verification adapter. It does not verify historical invocations, provider billing exports, discarded tokens, retry waste, or production savings. Those remain governed by the ULPA evidence contracts and independent reconciliation gates.
