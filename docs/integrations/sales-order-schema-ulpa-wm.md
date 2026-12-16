# Sales-Order Relational Schema Compatibility — ULPA + Waste Management

**Contract:** `ulpa.sales-operations-bridge/1.0`  
**Status:** Proposed integration contract; implementation and runtime tests NOT_RUN.  
**Source model:** the supplied SALESORDERHEADER / SALESORDERDETAIL / PRODUCT / CUSTOMER / ADDRESS / CUSTOMERADDRESS / PRODUCTCATEGORY / PRODUCTMODEL / PRODUCTMODELPRODUCTDESCR / PRODUCTDESCRIPTION relational model.

## 1. Integration boundary

This schema is a compatible **business-operations source adapter** for ULPA and Waste Management (WM). It does not replace or extend the provider-invocation event contract `ulpa.event/1.0`, the separate financial contract `ulpa.financial/1.0`, or their ledgers.

The source database remains the system of record for sales transactions. An adapter may produce privacy-safe, numeric-only operational measurements for WM and separately produce ULPA provider-invocation events when an actual AI provider invocation occurs in a sales workflow.

```text
Sales OLTP schema (source of truth)
  |                         |
  | aggregate, allowlisted  | actual provider invocation only
  v                         v
WM business-process       ULPA provider invocation recorder
measurement adapter       (one event per actual call)
  |                         |
  v                         v
WM numeric-only ledger    ULPA ulpa.event/1.0 ledger
  |                         |
  +------------+------------+
               v
       SCAR / independent verification
       (separate event types and provenance)
               |
               v
       Read-only reporting projections
```

WM means **Waste Management**: numeric accounting for measured waste, shrink, retries, regeneration, recovery, duplication, and unaccounted material. It is not Workflow Manager.

## 2. Relational source mapping

| Source entity / fields | Permitted adapter use | Prohibited inference or export |
|---|---|---|
| `SALESORDERHEADER`: `SalesOrderID`, `OrderDate`, `DueDate`, `ShipDate`, `Status`, `OnlineOrderFlag`, `SubTotal`, `TaxAmt`, `Freight`, `TotalDue`, `ModifiedDate` | Internal join key; order counts; date/latency buckets; measured monetary aggregates with currency metadata supplied by source configuration | Raw order IDs in ULPA; treating status alone as proof of waste; assuming currency if source does not declare it |
| `SALESORDERDETAIL`: `SalesOrderID`, `SalesOrderDetailID`, `OrderQty`, `UnitPrice`, `UnitPriceDiscount`, `LineTotal` | Internal line aggregation; measured quantity/value totals; discount totals; reconciliation of line totals to header subtotal | Raw line IDs; treating discounts as waste; treating quantity differences as shrink without an authoritative inventory measurement |
| `PRODUCT`: `ProductID`, `ProductCategoryID`, `ProductModelID`, `StandardCost`, `ListPrice`, `SellStartDate`, `SellEndDate`, `DiscontinuedDate` | Internal grouping by product/category/model; measured cost/list-price variance only when source semantics and currency are verified | Product names, numbers, photos, or direct catalog content in ULPA events |
| `CUSTOMER`: `CustomerID` | Internal join only, if strictly required for source-side aggregation | Customer identifier, account profile, or customer-level reporting dimensions in ULPA/WM exports |
| `CUSTOMERADDRESS`: customer/address relationship and `AddressType` | No default export; optional source-side aggregation by coarse address type only after privacy review | Customer/address join rows or address identifiers |
| `ADDRESS`: address lines, city, state/province, country, postal code | No adapter export | All address and location-level personal data |
| `PRODUCTCATEGORY`, `PRODUCTMODEL`, `PRODUCTDESCRIPTION`, `PRODUCTMODELPRODUCTDESCR` | Internal taxonomy joins; stable, non-sensitive category/model codes may be emitted only when explicitly allowlisted | Descriptions, localized text, names, and free text |

The supplied diagram identifies `SalesOrderHeader.CustomerID → Customer.CustomerID`; ship-to and bill-to address relationships use separate header foreign keys; and customer/address is many-to-many through `CUSTOMERADDRESS`. Product category/model relationships and localized product descriptions are separate from order-line accounting. The adapter must preserve those distinctions.

## 3. Two independent accounting lanes

### A. ULPA provider invocation lane

Only an actual AI provider call emits `ulpa.event/1.0`:

- one event per actual provider invocation, not per order, line, customer, or question;
- unique opaque `invocation_ref`; opaque non-reversible `question_ref`;
- exact provider and model identifiers;
- measured input/output numerations, outcome, retry/repair metadata, billing class, and evidence provenance;
- statuses remain `VERIFIED`, `PENDING`, `UNVERIFIABLE`, or `NOT_APPLICABLE`;
- cost is VERIFIED only against authoritative provider billing evidence at invocation granularity;
- no order/customer/product/address identifiers or sales free text in the provider event.

A sales order that triggers zero AI calls emits zero ULPA provider invocation events. A single order that triggers multiple provider calls emits one event per actual call, each with a distinct invocation reference.

### B. WM business-process measurement lane

WM may receive numeric operational aggregates derived from the sales source, subject to source provenance and explicit measurement definitions. Candidate measures include:

- order and line counts;
- measured quantities ordered and fulfilled, only if fulfillment quantities are actually present in a verified source;
- header subtotal versus sum of line totals, as a reconciliation variance;
- measured discount, freight, tax, and total amounts;
- elapsed-time distributions derived from valid order/due/ship timestamps;
- duplicate processing only when a stable source event or idempotency key proves duplication;
- recovery, discard, shrink, or unaccounted quantities only when a source system directly measures them.

The supplied schema has no explicit shipped quantity, returned quantity, inventory movement, cancellation reason, retry count, regeneration count, or AI token measurement. Those metrics are therefore **UNAVAILABLE from this schema alone**. Do not synthesize them from order status, dates, discounts, or quantity ordered.

## 4. Privacy and data minimization

The adapter must be allowlist-based and aggregate before leaving the source boundary.

Never export or persist in ULPA/WM:
- customer IDs, names, account numbers, addresses, postal codes, or customer/address bridge rows;
- raw order IDs or line IDs;
- product/customer free text, descriptions, comments, or images;
- payment-card data or authorization values;
- raw source rows, SQL result dumps, or reversible pseudonyms.

Opaque references must be random/non-reversible and must not encode source primary keys. Small-group suppression and aggregation thresholds must be applied before publishing dimensions that could re-identify a customer. The source-side join may use primary/foreign keys transiently, but those keys must not cross the adapter boundary.

## 5. Reconciliation and evidence rules

- Keep source-system provenance, extraction time, source snapshot/watermark, aggregation window, currency, unit, and evidence status explicit.
- Preserve null as unknown; never coerce missing values to zero.
- Use decimal arithmetic for money; reject binary floating-point inputs.
- Reconcile header `SubTotal` against the sum of associated `LineTotal` values, but retain any variance as a measured discrepancy, not automatically as waste.
- Do not sum `SubTotal`, `TaxAmt`, `Freight`, and `TotalDue` as independent costs; `TotalDue` is a total and may already include the other components.
- `StandardCost` and `ListPrice` are catalog attributes, not proof of realized cost or billed expenditure.
- A source snapshot is not independent verification. Preserve the source's identity, authorization, and provenance as separate fields.
- SCAR records should reference the aggregate artifact digest and contract version, not raw sales data.

## 6. Proposed aggregate envelope

This is a WM adapter envelope, not an extension to `ulpa.event/1.0`:

```json
{
  "contract": "ulpa.sales-operations-bridge/1.0",
  "source_system": "configured-source-id",
  "source_schema": "sales-order-relational",
  "window": {
    "from": "2026-01-01T00:00:00Z",
    "to": "2026-01-02T00:00:00Z"
  },
  "measures": {
    "orders_count": {"value": 0, "unit": "orders", "status": "PENDING"},
    "order_lines_count": {"value": 0, "unit": "lines", "status": "PENDING"},
    "ordered_quantity": {"value": null, "unit": "source-unit", "status": "UNVERIFIABLE"},
    "subtotal": {"value": null, "unit": "configured-currency", "status": "UNVERIFIABLE"},
    "line_total_reconciliation_delta": {"value": null, "unit": "configured-currency", "status": "UNVERIFIABLE"}
  },
  "provenance": {
    "snapshot_ref": "opaque-non-reversible-reference",
    "extracted_at": "2026-01-02T00:05:00Z",
    "aggregation_version": "1.0"
  }
}
```

The zeroes above are illustrative envelope defaults only; production adapters must populate them from measured source data. Unknown currency/unit or missing evidence must remain null/UNVERIFIABLE. Do not use this example as a live accounting record.

## 7. Acceptance gates

| Gate | Requirement | Initial status |
|---|---|---|
| Schema mapping | Validate actual source DDL, keys, nullability, precision, and referential constraints against this mapping | NOT_RUN |
| Privacy | Automated allowlist test proves no direct identifiers, free text, or raw row keys cross the boundary | NOT_RUN |
| Arithmetic | Decimal-only money calculations; header/line reconciliation tests | NOT_RUN |
| WM measurement | Every waste/shrink/recovery field has a direct measurement source and unit | NOT_RUN |
| ULPA isolation | Zero provider calls produce zero ULPA invocation events; N calls produce exactly N unique invocation events | NOT_RUN |
| Evidence | Source provenance, identity, authorization, and verification remain distinct | NOT_RUN |
| SCAR | Durable append, chain verification, and independent verifier tested against actual implementation | NOT_RUN |

## 8. Compatibility decision

**Compatible by adapter, not by schema conflation.** The sales schema is an operational source model. WM receives privacy-safe numeric aggregates. ULPA continues to record only actual AI provider invocations and their invocation-level evidence. Both may feed separately typed SCAR evidence and read-only projections. No production compatibility or runtime connection is claimed until the acceptance gates above pass against a pinned source database and implementation commit.


## 9. Cryptographic packet signing — liboqs only

The v2.4.0 browser draft's PBKDF2-derived HMAC-SHA-256 packet signature is **not accepted** for ULPA signing. The packet-signing implementation must use **liboqs ML-DSA-87 (FIPS 204)** through the native/backend signer. No HMAC, passphrase-derived MAC key, Ed25519 downgrade, or silent fallback is permitted.

- The existing SHA-256 JSONL chain remains a chain-integrity mechanism; it is not signer authentication and is not relabelled as a PQC signature.
- Packet signing is detached: canonicalize the packet without a `signature` member, prepend the domain-separation string `ULPA-PACKET-SIGNATURE/1.0\0`, and sign those exact bytes with liboqs `ML-DSA-87`.
- Signature envelope fields: `schema=ulpa.packet-signature/1.0`, `algorithm=ML-DSA-87`, configured `key_id`, and base64 signature bytes.
- Verification must use a separately provisioned trusted public key and liboqs verification. Signature presence is never sufficient for VERIFIED.
- Private keys are provisioned and stored outside Git, loaded only by a backend process from a protected file/HSM boundary. On POSIX, key files must exclude group/other permissions. Never store keys, passphrases, or credentials in browser localStorage, packet exports, source control, or SCAR metadata.
- Browser UI must call the authenticated local/backend signing endpoint. Web Crypto may be used for non-authoritative UI functions, but not to sign or claim a ULPA packet is cryptographically verified.
- If liboqs, the configured ML-DSA-87 implementation, the key, or trusted public key is unavailable, signing/verification fails closed. No HMAC compatibility mode.

The repository already declares `liboqs-python` in `requirements.txt`; the new backend module is `src/ulpa/signing.py`. Its test fixtures exercise interface behavior only and do not establish real liboqs runtime verification. Actual ML-DSA-87 key provisioning, sign/verify, interoperability, and deployment tests remain NOT_RUN until executed in the target environment.
