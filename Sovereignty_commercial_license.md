# Sovereignty Commercial Royalty Agreement — Negotiation Template

**Template ID:** OCS-SOV-COMM-1.0.0  
**Status:** DEAL-SPECIFIC NEGOTIATION TEMPLATE — NOT ITSELF AN EXECUTED LICENSEE AGREEMENT  
**Governing instrument:** SOVEREIGNTY LICENSE 2.2.2  
**Related schedule:** Schedule A — Commercial Royalty Schedule  
**Use:** Deal-specific agreement between a verified Licensor and a named commercial Licensee

> **Scope clarification.** This is a blank, deal-specific form for a future named Licensee; its negotiation-template status does not negate or reopen the Owner's separately recorded voice acceptance of the SOVEREIGNTY LICENSE 2.2.3 amendment. The Owner's identity and prior SCAR verification are recorded in that amendment, and no repeated Owner identity proof is required here. The blank fields below exist only to define the separate Licensee, Covered Materials, commercial scope, and mutually agreed pricing for a particular transaction. No universal rate is implied.

## 1. Parties and authority

**Licensor (lawful owner or authorized rights holder):** [Full legal name]  
**Entity type and jurisdiction (if applicable):** [Complete]  
**Notice address:** [Complete]  
**Authorized signatory and title:** [Complete]  
**Authority evidence reference:** [Chain-of-title or written authorization reference]

**Licensee:** [Full legal name]  
**Entity type and jurisdiction (if applicable):** [Complete]  
**Notice address:** [Complete]  
**Authorized signatory and title:** [Complete]

Each signatory represents that they are authorized to bind the named party. Repository ownership, account administration, commit access, or possession of an artifact is not a substitute for evidence of licensing authority.

## 2. Effective date and governing license

**Effective Date:** [Date of last valid signature, unless another date is expressly agreed]  
**Governing license:** SOVEREIGNTY LICENSE 2.2.2  
**Exact license artifact path:** `LICENSES/SOVEREIGNTY-LICENSE-2.2.2.md`  
**Verified SHA3-512 digest:** [Insert only after calculated from exact final published bytes]  
**Release/tag or immutable revision:** [Complete]

This Agreement supplements the governing license only for the Covered Materials and commercial rights expressly identified below and in Schedule A. It does not amend the text of SOVEREIGNTY LICENSE 2.2.2. If the governing license has not been validly approved and published by the lawful Licensor, the parties must obtain an independently valid grant before relying on this Agreement.

## 3. Covered Materials and exclusions

**Covered repository/repositories:** [Complete]  
**Covered paths, artifacts, versions, and immutable revisions:** [Attach manifest]  
**Ownership manifest identifier and digest:** [Complete]  
**Ownership/authority evidence:** [Attach or reference evidence]

Only the specific materials for which the Licensor has documented ownership or licensing authority may be covered.

The following remain excluded unless their lawful rights holders separately authorize the required rights in writing:

- OpenAI and other provider-owned models, APIs, services, software, documentation, brands, and Licensed Materials.
- Third-party and upstream code, packages, libraries, datasets, models, standards, and imported materials.
- Disputed, unverified, undocumented, or quarantined materials.
- Contributions for which the Licensor has no assignment, license, or other authority to grant the proposed rights.

AI-generated or AI-assisted output is not automatically a Covered Material. It must pass provenance and rights review and be expressly identified in the manifest.

## 4. Commercial grant

Subject to this Agreement, the governing license, and the executed Schedule A, the Licensor grants the Licensee a [non-exclusive / expressly negotiated exclusive] license to exercise only the following commercial rights:

**Authorized activities:** [Specify each permitted activity]  
**Territory:** [Complete]  
**Term:** [Start and end dates]  
**Authorized products/services:** [Complete]  
**Authorized channels and intermediaries:** [Complete]  
**Sublicensing authority, if any:** [Expressly specify; otherwise none]

No right is granted by implication. The Licensee may not grant downstream rights beyond the scope expressly authorized here and in Schedule A.

## 5. Royalty model and attribution

Select and complete the model(s) in Schedule A:

- Revenue-based: [Rate and defined Gross Attributable Revenue basis]
- Usage-based: [Unit, measurement, and rate]
- Fixed fee: [Amount and period]
- Hybrid: [Each component and calculation]

No rate or payment obligation is effective unless the relevant fields are completed and Schedule A is executed by both parties.

Where Covered Materials form only part of a larger product or service, the calculation must use the reasonable, documented attribution method required by License §8.6 and specified in Schedule A. Unrelated revenue must not be included merely because it is earned by the same organization.

OpenAI subscription charges, API usage charges, provider fees, and third-party license fees are not automatically revenue attributable to Sovereignty Covered Materials. If the parties intend to deduct or separately account for pass-through provider costs, they must expressly define the treatment and evidence in Schedule A. Do not infer an exclusion or deduction that the executed schedule does not state.

The same underlying Commercial Transaction must not be charged multiple times merely because it passes through authorized distributors, resellers, affiliates, or accounting systems, consistent with License §8.5. Schedule A must identify the responsible reporting party.

## 6. Accounting, reporting, and payment

The parties will follow License §13 and the completed Schedule A.

Unless a valid Schedule A provides otherwise under the governing license:

- Royalty statements and payments are quarterly, due within thirty calendar days after quarter-end.
- Statements identify the period, products/services, covered transactions, license and schedule versions, Gross Attributable Revenue or usage, permitted deductions, calculation, amount paid, and balance.
- The Licensee maintains complete and accurate records of covered commercial activity.
- Undisputed amounts remain payable while a documented dispute is resolved.

**Reporting period:** [Complete]  
**Statement delivery method:** [Complete]  
**Payment due date if varied:** [Complete]  
**Payment currency:** [Complete]  
**Permitted deductions:** [Complete]  
**Refunds, chargebacks, discounts, credits, and taxes:** [Complete]  
**Payment method:** [Specify securely in a separate confidential payment instruction; do not publish banking details in a public repository]

## 7. Records and audit

The Licensee will preserve the records required by License §§12–13, including covered artifact/revision, applicable license version and digest, authorization reference, distribution/commercial event, reporting period, calculation, and payment evidence.

Audit rights, notice, frequency, cost allocation, confidentiality, and dispute treatment are governed by License §13 unless the parties expressly complete a valid alternative in Schedule A. An audit must be limited to information reasonably necessary to verify the applicable obligations and must protect unrelated confidential information.

Corrections to append-only evidence must be represented by linked new records; historical records must not be silently overwritten.

## 8. Provider and third-party boundaries

8.1 This Agreement does not bind OpenAI or another non-party provider, amend any provider agreement, grant rights in provider services or models, or impose a royalty obligation on a provider that has not signed this Agreement.

8.2 The Licensee must comply with the OpenAI agreement and policies applicable to its account and service, where OpenAI services are used. The companion document `docs/licensing/OPENAI-PROVIDER-COMPATIBILITY.md` is a reference aid and does not amend OpenAI terms.

8.3 OpenAI Output is not automatically Sovereignty-owned or royalty-bearing. The parties may include only specifically identified materials for which the Licensor has established rights and which are listed in the ownership manifest.

8.4 Codex or other code-generation output may be subject to third-party licenses. The Licensee must preserve applicable notices and must not relicense third-party material under the Sovereignty License without authority.

8.5 Third-party materials remain governed by their original licenses and notices. No grant is made for material excluded from the Covered Materials manifest.

## 9. Attribution, distribution, and SCAR

The Licensee will preserve required copyright, attribution, license, and provenance notices and will record Distribution Events and Commercial Transactions as required by License §§7 and 12.

Each applicable event record should identify the actor/counterparty, action, UTC timestamp, repository/channel, reason, authorization reference, exact license version/digest, artifact hash, applicable commercial schedule, linked previous event hash, current event hash, and result.

A hash proves integrity of bytes or a recorded chain relationship; it does not independently prove authorship, ownership, identity, authorization, delivery, commercial value, or legal compliance.

Do not store API keys, access tokens, private keys, passwords, payment credentials, or unnecessary personal data in SCAR or public repository files.

## 10. Confidentiality and publicity

Each party will protect the other party's non-public confidential information and use it only to perform this Agreement. Confidential schedules, customer lists, pricing, payment details, and private provenance evidence must not be published without written authorization.

Neither party may use the other party's name, marks, or identity in a manner implying endorsement without express written permission.

## 11. Term, breach, and termination

**Term:** [Complete]  
**Renewal:** [Complete]  
**Notice address for breach:** [Complete]  
**Cure period, if varied from governing license:** [Complete]

Termination, cure, accrued payments, distribution cessation, audit, and survival are governed by License §§18 and 20 unless the parties expressly agree to a lawful, signed variation in Schedule A or a signed amendment.

Termination does not erase accrued payment obligations or historical distribution and accounting records.

## 12. Governing law and disputes

The governing law and dispute provisions of SOVEREIGNTY LICENSE 2.2.2 §19 apply unless the parties expressly complete and sign a different, legally reviewed provision here:

**Agreed variation, if any:** [Otherwise write "Governing license §19 applies."]

## 13. Entire agreement and amendments

This Agreement, its completed and executed Schedule A, the identified governing license, and any signed amendments constitute the parties' agreement for the specific commercial grant described here.

A change to the Sovereignty License itself must follow its version-control requirements. No repository update, hash, SCAR event, or unilateral document edit silently amends this Agreement. Any amendment must identify the provisions changed and be signed by authorized representatives of both parties.

## 14. Signatures

**LICENSOR**

Legal name: [Complete]  
Authorized signatory: [Complete]  
Title: [Complete]  
Signature: __________________________________  
Date: _______________________________________

**LICENSEE**

Legal name: [Complete]  
Authorized signatory: [Complete]  
Title: [Complete]  
Signature: __________________________________  
Date: _______________________________________

---

# Schedule A — Commercial Royalty Schedule (Deal-Specific)

**Schedule ID/version:** [Complete]  
**Agreement date:** [Complete]  
**Governing license version:** SOVEREIGNTY LICENSE 2.2.2  
**Verified license digest:** [Complete only after exact-byte calculation]  
**Ownership manifest ID/digest:** [Complete]

## A.1 Parties and responsible entity

- Licensor legal name: [Complete]
- Licensee legal name: [Complete]
- Authorized affiliates: [List or "None"]
- Authorized distributors/resellers/intermediaries: [List or "None"]
- Single responsible reporting entity: [Complete]

## A.2 Covered Materials

- Covered repository/repositories: [Complete]
- Covered paths/artifacts/revisions: [Attach exact manifest]
- Ownership evidence references: [Complete]
- Explicit exclusions: [Complete]
- Product/service incorporating the Covered Materials: [Complete]

## A.3 Authorized commercial rights

- Authorized commercial activities: [Complete]
- Territory: [Complete]
- Term: [Complete]
- Authorized channels: [Complete]
- Sublicensing rights: [Complete or "None"]
- Restrictions and conditions: [Complete]

## A.4 Royalty calculation

- Selected model: [Revenue-based / Usage-based / Fixed / Hybrid]

### A.4.1 Flexible pricing and affordability record

- Licensee organization size / capacity band (if relevant): [Define objectively or "Not used"]
- Covered deployment scope and usage band: [Define measurable basis]
- Attributable revenue band (if relevant): [Define basis and period, or "Not used"]
- Pricing option selected: [Revenue percentage / Metered usage / Fixed / Capped / Graduated tiers / Introductory period / Hardship-adjusted / Hybrid]
- Affordability or staged-entry adjustment: [Describe, or "None"]
- Licensor cost/value factors considered: [Describe]
- Comparable-case consistency rationale: [Brief explanation]
- Evidence supplied: [Good-faith declaration / Redacted evidence / Usage summary / Independent accountant / Other]
- Review date and objective adjustment triggers: [Complete]
- Change control: [Written agreement by both parties; prospective effective date]
- Renewal / hardship discussion process: [Complete]

The parties may negotiate different terms for different providers or Licensees. They should consider financial capacity, actual covered usage, deployment scope, attributable revenue, expected benefit, and the Licensor's reasonable costs and value contributed. The parties may use a staged, capped, graduated, fixed, usage-based, revenue-based, or hybrid structure. No model, tier, rate, minimum, cap, or hardship adjustment applies unless expressly completed and signed.

The Licensee need not disclose unrelated customer information, credentials, source code, personal data, or complete company financial records merely to request an affordability adjustment. Any supporting evidence must be proportionate, relevant, confidential, and limited to the pricing decision.

Neither party may unilaterally change the agreed pricing. Changes require written acceptance by authorized representatives of both parties and apply prospectively unless a lawful signed amendment expressly states otherwise. A review trigger starts negotiation only; it does not automatically change the price.

No blank field creates a rate, fee, minimum, threshold, cap, or commercial right. No fee may be counted twice for the same underlying transaction. The Licensor may not include unrelated revenue or third-party/provider charges; the Licensee may not avoid an agreed charge by shifting the same covered transaction through an affiliate, reseller, bundle, or alternate label. The agreed attribution method in this Schedule controls.

- Rate and unit: [Complete]
- Gross Attributable Revenue definition: [Complete]
- Attribution method for mixed products/services: [Complete]
- Provider/API pass-through fee treatment: [Complete]
- Permitted deductions: [Complete]
- Refund/chargeback/credit/tax treatment: [Complete]
- Currency and exchange-rate method: [Complete]
- Minimums, caps, or thresholds: [Complete or "None"]

No blank field creates a default rate, fee, minimum, or commercial right.

## A.5 Reporting, payment, and audit

- Reporting period: [Complete]
- Statement due date: [Complete]
- Payment due date: [Complete]
- Payment currency: [Complete]
- Evidence/record retention: [Complete, subject to License §12 and law]
- Audit contact and process: [Complete]
- Dispute contact and process: [Complete]

## A.6 Execution

The parties confirm that the Covered Materials, ownership authority, commercial rights, attribution method, rate, deductions, reporting entity, and payment terms have been completed and accepted.

Licensor signatory: __________________________ Date: __________

Licensee signatory: __________________________ Date: __________

**Schedule A status:** [NEGOTIATION / EXECUTED]

Commercial authorization exists only when the governing license is effective, Licensor authority and Covered Materials are verified, all required terms are completed, and valid authorized signatures are present.

---

**Template disposition:** Negotiation draft only. Not executed. No rate or commercial grant is created. Legal counsel should review the completed transaction documents before signature or commercial reliance.
