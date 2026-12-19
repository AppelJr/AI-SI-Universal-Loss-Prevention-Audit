import json
import unittest
from datetime import datetime, timezone

from scripts.runner_rotation import (
    Pool, build_event, choose_pool, parse_actions_minutes, parse_pools,
)


class RunnerRotationTests(unittest.TestCase):
    def setUp(self):
        self.pools = parse_pools(json.dumps([
            {"name": "ubuntu-latest", "labels": ["ubuntu-latest"], "kind": "hosted"},
            {"name": "linux-self-hosted", "labels": ["self-hosted", "linux", "x64"], "kind": "self-hosted"},
            {"name": "ubuntu-24.04-arm", "labels": ["ubuntu-24.04-arm"], "kind": "hosted"},
        ]))

    def test_usage_limit_response_reroutes_to_next_available_pool(self):
        selected, reason = choose_pool(
            self.pools, set(), minutes_used=950, minute_limit=1000,
            usage_limit_reached=True, source_pool="ubuntu-latest",
        )
        self.assertEqual(selected.name, "ubuntu-24.04-arm")
        self.assertEqual(reason, "usage_limit_reached")

    def test_usage_limit_recovery_prefers_newly_available_self_hosted_pool(self):
        selected, reason = choose_pool(
            self.pools, {"linux-self-hosted"}, minutes_used=990, minute_limit=1000,
            usage_limit_reached=True, source_pool="ubuntu-latest",
        )
        self.assertEqual(selected.name, "linux-self-hosted")
        self.assertEqual(reason, "usage_limit_reached")

    def test_eighty_percent_threshold_moves_hosted_dispatch_to_fallback(self):
        selected, reason = choose_pool(
            self.pools, set(), minutes_used=800, minute_limit=1000,
            source_pool="ubuntu-latest",
        )
        self.assertEqual(selected.name, "ubuntu-24.04-arm")
        self.assertEqual(reason, "threshold_80_percent")

    def test_self_hosted_pool_has_priority_over_hosted_fallback(self):
        selected, reason = choose_pool(
            self.pools, {"linux-self-hosted"}, minutes_used=990, minute_limit=1000,
        )
        self.assertEqual(selected.name, "linux-self-hosted")
        self.assertEqual(reason, "self_hosted_priority")

    def test_new_billing_cycle_with_low_usage_returns_to_primary_pool(self):
        # Billing usage is fetched for the current UTC calendar month on every dispatch.
        selected, reason = choose_pool(
            self.pools, set(), minutes_used=0, minute_limit=1000,
        )
        self.assertEqual(selected.name, "ubuntu-latest")
        self.assertEqual(reason, "below_threshold_primary")

    def test_missing_fallback_is_explicit_not_a_false_reroute(self):
        only_primary = [Pool("ubuntu-latest", ("ubuntu-latest",), "hosted")]
        selected, reason = choose_pool(
            only_primary, set(), minutes_used=1000, minute_limit=1000,
            usage_limit_reached=True, source_pool="ubuntu-latest",
        )
        self.assertIsNone(selected)
        self.assertEqual(reason, "no_fallback_pool_available")

    def test_billing_usage_only_counts_explicit_actions_minutes(self):
        payload = {"usageItems": [
            {"product": "Actions", "unitType": "minutes", "grossQuantity": 700},
            {"product": "Packages", "unitType": "GB", "grossQuantity": 8},
            {"product": "Actions", "unitType": "USD", "grossQuantity": 2},
        ]}
        self.assertEqual(parse_actions_minutes(payload), 700.0)

    def test_structured_event_has_required_fields_and_no_secret_material(self):
        selected, reason = choose_pool(
            self.pools, set(), minutes_used=950, minute_limit=1000,
            usage_limit_reached=True, source_pool="ubuntu-latest",
        )
        event = build_event(
            now=datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc),
            account="AppelJr", cycle="2026-12", reason=reason,
            source_pool="ubuntu-latest", selected=selected,
            minutes_used=950, minute_limit=1000, billing_status="verified",
        )
        required = {"timestamp", "trigger_reason", "source_pool", "destination_pool", "billing_cycle"}
        self.assertTrue(required.issubset(event))
        serialized = json.dumps(event).casefold()
        self.assertNotIn("token", serialized)
        self.assertNotIn("secret", serialized)
        self.assertEqual(event["destination_pool"], "ubuntu-24.04-arm")

    def test_missing_minute_unit_is_unverifiable(self):
        payload = {"usageItems": [
            {"product": "Actions", "unitType": "USD", "quantity": 20}
        ]}
        self.assertIsNone(parse_actions_minutes(payload))


if __name__ == "__main__":
    unittest.main()
