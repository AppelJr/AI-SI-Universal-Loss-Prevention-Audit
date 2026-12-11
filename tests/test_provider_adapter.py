"""Acceptance-test skeleton for Provider Verification Adapter Interface v1.0.1.

These tests enforce common invariants. They do not claim any live provider
is connected. Provider-specific suites are added only when real evidence
sources are available.
"""
from __future__ import annotations

import unittest
from datetime import datetime, timezone

from ulpa.provider import (
    EvidenceGranularity,
    EvidenceRef,
    EvidenceSourceKind,
    EvidenceStatus,
    FieldEvidence,
    InvocationQuery,
    InvocationRecord,
    InvocationStatus,
    MismatchCode,
    ProviderCapabilities,
    ReconciliationResult,
    cannot_verify_from_aggregate,
    discarded_tokens_require_measurement,
    enforce_no_content_fields,
)


def _fe(value, status=EvidenceStatus.PENDING, evidence=()):
    return FieldEvidence(value=value, status=status, evidence=tuple(evidence))


def _ref(kind=EvidenceSourceKind.PROVIDER_RESPONSE, gran=EvidenceGranularity.INVOCATION):
    return EvidenceRef(
        source_kind=kind,
        source_record_ref="ref-1",
        observed_at_utc=datetime.now(timezone.utc).isoformat(),
        granularity=gran,
    )


def _record(**overrides):
    base = dict(
        event_id="evt-1",
        question_ref="qst_" + "a" * 32,
        invocation_ref="inv_" + "b" * 32,
        request_id=_fe("req-1"),
        timestamp_utc=_fe(datetime.now(timezone.utc).isoformat()),
        inference_provider=_fe("provider.example"),
        request_model=_fe("model-v1"),
        response_model=_fe("model-v1"),
        model_version=_fe(None, EvidenceStatus.UNVERIFIABLE),
        input_tokens=_fe(10),
        output_tokens=_fe(20),
        cached_input_tokens=_fe(None, EvidenceStatus.NOT_APPLICABLE),
        retry_count=_fe(0),
        correction_tokens=_fe(None, EvidenceStatus.UNVERIFIABLE),
        discarded_tokens=_fe(None, EvidenceStatus.UNVERIFIABLE),
        billed_cost_microunits=_fe(None, EvidenceStatus.PENDING),
    )
    base.update(overrides)
    return InvocationRecord(**base)


class ContentBoundaryTests(unittest.TestCase):
    def test_content_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "content fields forbidden"):
            enforce_no_content_fields({"prompt": "never"})

    def test_allowed_numeric_fields_pass(self):
        enforce_no_content_fields(
            {"input_tokens": 10, "output_tokens": 20, "provider": "x"}
        )


class AggregateEvidenceTests(unittest.TestCase):
    def test_aggregate_only_cannot_verify_invocation(self):
        agg = _ref(gran=EvidenceGranularity.AGGREGATE)
        fields = _record(
            input_tokens=_fe(10, EvidenceStatus.PENDING, (agg,)),
            output_tokens=_fe(20, EvidenceStatus.PENDING, (agg,)),
            billed_cost_microunits=_fe(None, EvidenceStatus.PENDING, (agg,)),
        )
        result = ReconciliationResult(
            invocation_status=InvocationStatus.UNVERIFIABLE,
            fields=fields,
            mismatch_codes=(MismatchCode.UNSUPPORTED_GRANULARITY,),
            reconciled_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        self.assertTrue(cannot_verify_from_aggregate(result))

    def test_invocation_granularity_can_verify(self):
        inv = _ref(gran=EvidenceGranularity.INVOCATION)
        fields = _record(
            input_tokens=_fe(10, EvidenceStatus.VERIFIED, (inv,)),
            output_tokens=_fe(20, EvidenceStatus.VERIFIED, (inv,)),
        )
        result = ReconciliationResult(
            invocation_status=InvocationStatus.PASS,
            fields=fields,
            mismatch_codes=(),
            reconciled_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        self.assertFalse(cannot_verify_from_aggregate(result))


class DiscardedTokenRulesTests(unittest.TestCase):
    def test_unmeasured_discarded_tokens_are_unverifiable(self):
        discarded = _fe(25, EvidenceStatus.PENDING)
        self.assertFalse(discarded_tokens_require_measurement(discarded))

    def test_measured_discarded_tokens_require_evidence(self):
        inv = _ref(kind=EvidenceSourceKind.RUNTIME_METER)
        discarded = _fe(25, EvidenceStatus.VERIFIED, (inv,))
        self.assertTrue(discarded_tokens_require_measurement(discarded))

    def test_null_discarded_is_acceptable(self):
        discarded = _fe(None, EvidenceStatus.UNVERIFIABLE)
        self.assertTrue(discarded_tokens_require_measurement(discarded))


class NullIsNotZeroTests(unittest.TestCase):
    def test_null_is_preserved(self):
        rec = _record(input_tokens=_fe(None, EvidenceStatus.PENDING))
        self.assertIsNone(rec.input_tokens.value)

    def test_zero_is_distinct_from_null(self):
        rec = _record(retry_count=_fe(0, EvidenceStatus.VERIFIED))
        self.assertEqual(rec.retry_count.value, 0)


class StatusEnumTests(unittest.TestCase):
    def test_invocation_status_values(self):
        self.assertEqual(InvocationStatus.PASS, "PASS")
        self.assertEqual(InvocationStatus.QUARANTINE, "QUARANTINE")
        self.assertEqual(InvocationStatus.UNVERIFIABLE, "UNVERIFIABLE")

    def test_evidence_status_values(self):
        self.assertEqual(EvidenceStatus.VERIFIED, "VERIFIED")
        self.assertEqual(EvidenceStatus.NOT_APPLICABLE, "NOT_APPLICABLE")


if __name__ == "__main__":
    unittest.main()
