"""ULPA-FIN-001 contract and isolation tests.

Fixtures below exercise local arithmetic and fail-closed contracts only. They are
not provider evidence, billing exports, production signatures, or integration PASS.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from ulpa.financial import (
    BillingEvidence,
    EvidenceClass,
    EvidenceSource,
    FinancialContractError,
    FinancialEvent,
    FinancialLane,
    FinancialMeasure,
    IdentityFinancialLedger,
    GENESIS,
    VerificationStatus,
    calculate_projected_savings,
    reconcile_identity_event,
    validate_model_temperature,
)

IDENTITY_A = "identity_" + "a" * 32
IDENTITY_B = "identity_" + "b" * 32
STAMP = "2026-12-15T12:00:00Z"


def financial_event(identity=IDENTITY_A, *, lane=FinancialLane.API_TOKEN,
                    amount=1000, evidence_class=EvidenceClass.PUBLISHED_LIST_PRICE,
                    status=VerificationStatus.PENDING, currency="USD",
                    billing_ref=None, domain="general"):
    return FinancialEvent(
        event_id="evt-" + identity[-4:] + "-" + str(amount),
        identity_id=identity,
        observed_at=STAMP,
        lane=lane,
        event_type="FINANCIAL_MEASUREMENT",
        amount_minor_units=amount,
        currency=currency if amount is not None else None,
        evidence_class=evidence_class,
        verification_status=status,
        evidence_ref=None,
        billing_evidence_ref=billing_ref,
        domain=domain,
        unit="USD minor currency units" if currency else "count",
    )


class FinancialContractTests(unittest.TestCase):
    def test_every_measure_requires_unit_evidence_class_and_status(self):
        measure = FinancialMeasure(
            Decimal("0.0"), "USD minor currency units",
            EvidenceClass.COUNTERFACTUAL_MODEL, VerificationStatus.PENDING,
        )
        self.assertEqual(measure.value, Decimal("0.0"))
        with self.assertRaises(FinancialContractError):
            FinancialMeasure(Decimal("1"), "", EvidenceClass.COUNTERFACTUAL_MODEL,
                             VerificationStatus.PENDING)
        with self.assertRaises(FinancialContractError):
            FinancialMeasure(1.0, "USD", EvidenceClass.COUNTERFACTUAL_MODEL,
                             VerificationStatus.PENDING)

    def test_financial_event_rejects_content_fields(self):
        event = financial_event()
        mapping = event.to_mapping()
        mapping["prompt"] = "must never be persisted"
        with self.assertRaisesRegex(FinancialContractError, "content-bearing"):
            FinancialEvent.from_mapping(mapping)

    def test_null_is_not_zero_and_zero_is_a_measured_value(self):
        zero = financial_event(amount=0)
        unknown = financial_event(amount=None)
        self.assertEqual(zero.amount_minor_units, 0)
        self.assertIsNone(unknown.amount_minor_units)
        self.assertIsNone(unknown.currency)

    def test_accounting_lanes_are_not_interchangeable(self):
        with self.assertRaisesRegex(FinancialContractError, "subscription economics"):
            financial_event(
                lane=FinancialLane.SUBSCRIPTION,
                evidence_class=EvidenceClass.PUBLISHED_LIST_PRICE,
            )

    def test_medical_unknown_intake_context_is_preserved_without_diagnosis(self):
        event = financial_event(domain="medical_unknown_injury_class")
        self.assertEqual(event.domain, "medical_unknown_injury_class")

    def test_model_temperature_ceiling_is_point_three(self):
        self.assertEqual(validate_model_temperature("0.3"), Decimal("0.3"))
        with self.assertRaises(FinancialContractError):
            validate_model_temperature("0.31")


class IdentityIsolationTests(unittest.TestCase):
    def test_each_identity_gets_an_independent_chain_and_storage_path(self):
        with tempfile.TemporaryDirectory() as root:
            ledger_a = IdentityFinancialLedger(root, IDENTITY_A)
            ledger_b = IdentityFinancialLedger(root, IDENTITY_B)
            ledger_a.append(financial_event(IDENTITY_A))
            ledger_b.append(financial_event(IDENTITY_B, amount=2000))
            self.assertNotEqual(ledger_a.path, ledger_b.path)
            self.assertTrue(ledger_a.verify()["valid"])
            self.assertTrue(ledger_b.verify()["valid"])
            self.assertEqual(ledger_a.verify()["entries"], 1)
            self.assertEqual(ledger_b.verify()["entries"], 1)
            entry_a = next(iter(ledger_a.iter_entries()))
            entry_b = next(iter(ledger_b.iter_entries()))
            self.assertEqual(entry_a["hash_algorithm"], "blake3")
            self.assertEqual(entry_b["hash_algorithm"], "blake3")
            self.assertEqual(next(iter(ledger_a.iter_entries()))["prev_hash"], GENESIS)
            self.assertEqual(next(iter(ledger_b.iter_entries()))["prev_hash"], GENESIS)

    def test_sha256_financial_ledger_records_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = IdentityFinancialLedger(root, IDENTITY_A)
            legacy = {"hash_algorithm": "sha256", "identity_id": IDENTITY_A,
                      "prev_hash": "0" * 64, "entry_hash": "0" * 64}
            ledger.path.parent.mkdir(parents=True, exist_ok=True)
            ledger.path.write_text(json.dumps(legacy) + "\\n", encoding="utf-8")
            state = ledger.verify()
            self.assertFalse(state["valid"])
            self.assertIn("non-BLAKE3", " ".join(state["errors"]))

    def test_cross_identity_append_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = IdentityFinancialLedger(root, IDENTITY_A)
            with self.assertRaisesRegex(FinancialContractError, "does not match"):
                ledger.append(financial_event(IDENTITY_B))
            self.assertEqual(ledger.verify()["entries"], 0)

    def test_duplicate_event_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = IdentityFinancialLedger(root, IDENTITY_A)
            event = financial_event()
            ledger.append(event)
            with self.assertRaisesRegex(FinancialContractError, "duplicate event_id"):
                ledger.append(event)

    def test_tampered_identity_ledger_fails_and_refuses_append(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = IdentityFinancialLedger(root, IDENTITY_A)
            ledger.append(financial_event())
            entry = json.loads(ledger.path.read_text(encoding="utf-8"))
            entry["amount_minor_units"] = 999999
            ledger.path.write_text(json.dumps(entry) + "\n", encoding="utf-8")
            self.assertFalse(ledger.verify()["valid"])
            with self.assertRaisesRegex(FinancialContractError, "invalid identity ledger"):
                ledger.append(financial_event(amount=2000))

    def test_incomplete_trailing_record_fails_and_refuses_append(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = IdentityFinancialLedger(root, IDENTITY_A)
            ledger.append(financial_event())
            raw = ledger.path.read_bytes()
            self.assertTrue(raw.endswith(b"\n"))
            ledger.path.write_bytes(raw[:-1])
            state = ledger.verify()
            self.assertFalse(state["valid"])
            self.assertIn("incomplete trailing record", " ".join(state["errors"]))
            with self.assertRaisesRegex(FinancialContractError, "invalid identity ledger"):
                ledger.append(financial_event(amount=2000))

    def test_cross_identity_reconciliation_is_rejected(self):
        event = financial_event(IDENTITY_A, billing_ref="billing-ref")
        evidence = BillingEvidence(
            identity_id=IDENTITY_B, lane=FinancialLane.API_TOKEN,
            source=EvidenceSource.PROVIDER_BILLING_EXPORT,
            evidence_ref="billing-ref", currency="USD", amount_minor_units=1000,
            observed_at=STAMP,
        )
        with self.assertRaisesRegex(FinancialContractError, "cross-identity"):
            reconcile_identity_event(event, evidence, evidence_verifier=lambda _: True)

    def test_unverified_provider_billing_remains_blocked(self):
        event = financial_event(billing_ref="billing-ref")
        evidence = BillingEvidence(
            identity_id=IDENTITY_A, lane=FinancialLane.API_TOKEN,
            source=EvidenceSource.PROVIDER_BILLING_EXPORT,
            evidence_ref="billing-ref", currency="USD", amount_minor_units=1000,
            observed_at=STAMP,
        )
        with self.assertRaisesRegex(FinancialContractError, "BLOCKED"):
            reconcile_identity_event(event, evidence, evidence_verifier=lambda _: True)


class CounterfactualArithmeticTests(unittest.TestCase):
    def test_projected_delta_is_exact_and_never_claimed_as_verified(self):
        baseline = financial_event(amount=1100)
        intervention = financial_event(amount=200)
        result = calculate_projected_savings(baseline, intervention)
        self.assertEqual(result.value, Decimal("900"))
        self.assertEqual(result.unit, "USD minor currency units")
        self.assertEqual(result.evidence_class, EvidenceClass.COUNTERFACTUAL_MODEL)
        self.assertEqual(result.verification_status, VerificationStatus.PENDING)

    def test_unknown_amount_cannot_be_coerced_to_zero(self):
        baseline = financial_event(amount=None)
        intervention = financial_event(amount=200)
        with self.assertRaisesRegex(FinancialContractError, "unknown"):
            calculate_projected_savings(baseline, intervention)

    def test_cross_lane_savings_are_rejected(self):
        baseline = financial_event(amount=1000)
        intervention = financial_event(
            lane=FinancialLane.INTERNAL_SERVING, amount=100,
            evidence_class=EvidenceClass.AUTHORITATIVE_INTERNAL_COST,
            billing_ref="internal-billing-ref",
        )
        with self.assertRaisesRegex(FinancialContractError, "cross-lane"):
            calculate_projected_savings(baseline, intervention)


if __name__ == "__main__":
    unittest.main()
