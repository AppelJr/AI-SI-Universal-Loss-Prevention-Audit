from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from ulpa.contracts import AuditEvent, EvidenceGranularity
from ulpa.diamond import AuditDimension, verify_invocation
from ulpa.ledger import HashChainLedger
from ulpa.pricing import RateCard


def audit_event(**changes):
    values = {
        "event_id": str(uuid4()),
        "observed_at": "2026-12-11T12:00:00Z",
        "invocation_ref": "inv_" + "a" * 32,
        "question_ref": "qst_" + "b" * 32,
        "provider": "provider.example",
        "model": "exact-model-v1",
        "event_type": "PROVIDER_INVOCATION",
        "invocation_status": "PASS",
        "evidence_status": "VERIFIED",
        "measurement_source": "provider_usage_export",
        "evidence_ref": "evidence_" + "c" * 32,
        "evidence_granularity": EvidenceGranularity.INVOCATION.value,
        "input_tokens": 1_000_000,
        "output_tokens": 500_000,
    }
    values.update(changes)
    return AuditEvent.from_mapping(values)


class DiamondGateTests(unittest.TestCase):
    def test_verified_invocation_passes_dimensions_in_order(self):
        decision = verify_invocation(audit_event())
        self.assertTrue(decision.accepted)
        self.assertEqual(
            decision.passed,
            (
                AuditDimension.IDENTITY,
                AuditDimension.TEMPORAL,
                AuditDimension.CONTEXT,
                AuditDimension.PROVENANCE,
                AuditDimension.AUTHORITY,
            ),
        )

    def test_aggregate_evidence_cannot_enter_invocation_report(self):
        event = audit_event(
            evidence_status="PENDING",
            evidence_granularity=EvidenceGranularity.AGGREGATE.value,
        )
        decision = verify_invocation(event)
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.failed_dimension, AuditDimension.PROVENANCE)

    def test_pending_evidence_fails_authority_dimension(self):
        event = audit_event(evidence_status="PENDING")
        decision = verify_invocation(event)
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.failed_dimension, AuditDimension.AUTHORITY)


class PricingTests(unittest.TestCase):
    def setUp(self):
        self.rate = RateCard(
            provider="provider.example",
            model="exact-model-v1",
            input_microunits_per_million=15_000_000,
            output_microunits_per_million=60_000_000,
            currency="USD",
            source_url="https://provider.example/pricing",
            effective_at="2026-12-01T00:00:00Z",
            retrieved_at="2026-12-11T12:00:00Z",
        )

    def test_calculates_input_and_output_list_price(self):
        estimate = self.rate.calculate(audit_event())
        self.assertEqual(estimate.input_microunits, 15_000_000)
        self.assertEqual(estimate.output_microunits, 30_000_000)
        self.assertEqual(estimate.total_microunits, 45_000_000)
        self.assertTrue(estimate.complete)
        self.assertEqual(estimate.basis, "PUBLISHED_LIST_PRICE_ESTIMATE")

    def test_unknown_token_count_does_not_become_zero(self):
        estimate = self.rate.calculate(audit_event(output_tokens=None))
        self.assertEqual(estimate.input_microunits, 15_000_000)
        self.assertIsNone(estimate.output_microunits)
        self.assertIsNone(estimate.total_microunits)
        self.assertFalse(estimate.complete)

    def test_list_price_requires_verified_exact_model_evidence(self):
        pending = audit_event(evidence_status="PENDING")
        with self.assertRaisesRegex(ValueError, "verified invocation-level"):
            self.rate.calculate(pending)

        different_model = audit_event(model="another-model")
        with self.assertRaisesRegex(ValueError, "exactly match"):
            self.rate.calculate(different_model)

    def test_rejects_non_https_pricing_source(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            RateCard(
                provider="provider.example",
                model="exact-model-v1",
                input_microunits_per_million=1,
                output_microunits_per_million=1,
                currency="USD",
                source_url="http://provider.example/pricing",
                effective_at="2026-12-01T00:00:00Z",
                retrieved_at="2026-12-11T12:00:00Z",
            )

    def test_comparison_keeps_estimates_separate_and_incomplete_total_unknown(self):
        complete = audit_event(
            cost_microunits=2_000_000,
            currency="USD",
            billing_evidence_kind="PROVIDER_BILLING_EXPORT",
            billing_evidence_ref="invoice_" + "e" * 32,
        )
        incomplete = audit_event(output_tokens=None, cost_microunits=None, currency=None)
        with tempfile.TemporaryDirectory() as directory:
            ledger = HashChainLedger(Path(directory) / "events.jsonl")
            ledger.append(complete)
            ledger.append(incomplete)
            report = ledger.verified_model_comparison(
                {("provider.example", "exact-model-v1"): self.rate}
            )

        model = report["models"][0]
        price = model["published_list_price"]
        self.assertEqual(model["cost_microunits_by_currency"]["USD"], 2_000_000)
        self.assertEqual(price["basis"], "PUBLISHED_LIST_PRICE_ESTIMATE")
        self.assertEqual(price["known_total_microunits"], 45_000_000)
        self.assertEqual(price["incomplete_invocations"], 1)
        self.assertIsNone(price["total_microunits"])


if __name__ == "__main__":
    unittest.main()
