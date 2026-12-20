from __future__ import annotations

import os
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
from psycopg import errors


ROOT = Path(__file__).resolve().parents[1]
BASE_SQL = (ROOT / "migrations/001_lane_isolation_base.sql").read_text()
ENFORCEMENT_SQL = (ROOT / "migrations/002_lane_identity_enforcement.sql").read_text()
EXTENSION_SQL = (ROOT / "migrations/003_retry_handoff_containment.sql").read_text()
DSN = os.environ.get("ULPA_TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ulpa_test")


def uid() -> uuid.UUID:
    return uuid.uuid4()


class LaneIsolationPostgresTests(unittest.TestCase):
    """These tests execute the migrations and attack PostgreSQL directly."""

    def setUp(self) -> None:
        self.conn = psycopg.connect(DSN)
        if self.conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", ("ulpa_app",)).fetchone() is None:
            self.conn.execute("CREATE ROLE ulpa_app NOLOGIN")
        self.conn.execute("DROP SCHEMA IF EXISTS ulpa_lane CASCADE")
        self.conn.commit()
        self.conn.execute(BASE_SQL)
        self.conn.execute(ENFORCEMENT_SQL)
        self.conn.execute(EXTENSION_SQL)
        self.conn.commit()
        self.account = "acct-test"
        self.lane = "lane-primary"
        self.provider = "openai"
        self.unit = "tokens"
        self.epoch = uid()
        self.meter = uid()
        self.conn.execute(
            """INSERT INTO ulpa_lane.lane_meter
               (meter_id, account_id, lane_id, provider_id, unit, epoch_id, granted_units)
               VALUES (%s,%s,%s,%s,%s,%s,1000)""",
            (self.meter, self.account, self.lane, self.provider, self.unit, self.epoch),
        )
        self.operation = uid()
        self.conn.execute(
            """INSERT INTO ulpa_lane.operation
               (operation_id, account_id, lane_id, provider_id, unit, meter_id, epoch_id, idempotency_key)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (self.operation, self.account, self.lane, self.provider, self.unit,
             self.meter, self.epoch, "op-" + str(self.operation)),
        )
        self.conn.commit()

    def tearDown(self) -> None:
        self.conn.execute("DROP SCHEMA IF EXISTS ulpa_lane CASCADE")
        self.conn.commit()
        self.conn.close()

    def new_meter(self, *, provider: str, unit: str = "tokens", lane: str | None = None,
                  grant: int = 1000) -> tuple[uuid.UUID, uuid.UUID]:
        meter, epoch = uid(), uid()
        self.conn.execute(
            """INSERT INTO ulpa_lane.lane_meter
               (meter_id, account_id, lane_id, provider_id, unit, epoch_id, granted_units)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (meter, self.account, lane or self.lane, provider, unit, epoch, grant),
        )
        self.conn.commit()
        return meter, epoch

    def new_operation(self, *, meter: uuid.UUID, provider: str, unit: str,
                      lane: str, epoch: uuid.UUID) -> uuid.UUID:
        op = uid()
        self.conn.execute(
            """INSERT INTO ulpa_lane.operation
               (operation_id, account_id, lane_id, provider_id, unit, meter_id, epoch_id, idempotency_key)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (op, self.account, lane, provider, unit, meter, epoch, "op-" + str(op)),
        )
        self.conn.commit()
        return op

    def draw(self, operation: uuid.UUID, request: str, amount: int) -> uuid.UUID:
        return self.conn.execute(
            "SELECT ulpa_lane.draw_usage(%s,%s,%s,%s)",
            (operation, request, amount, uid()),
        ).fetchone()[0]

    def test_composite_fk_rejects_direct_cross_lane_provider_and_unit_draws(self):
        other_meter, other_epoch = self.new_meter(provider="anthropic")
        cases = [
            (self.account, "lane-other", self.provider, "tokens", self.meter, self.epoch),
            (self.account, self.lane, "anthropic", "tokens", self.meter, self.epoch),
            (self.account, self.lane, self.provider, "compute_seconds", self.meter, self.epoch),
            (self.account, self.lane, "anthropic", "tokens", other_meter, other_epoch),
        ]
        for account, lane, provider, unit, meter, epoch in cases:
            with self.subTest(lane=lane, provider=provider, unit=unit):
                with self.assertRaises(errors.ForeignKeyViolation):
                    self.conn.execute(
                        """INSERT INTO ulpa_lane.usage_draw
                           (draw_id, operation_id, meter_id, account_id, lane_id, provider_id,
                            unit, epoch_id, request_key, amount)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,1)""",
                        (uid(), self.operation, meter, account, lane, provider, unit, epoch, "bad-" + str(uid())),
                    )
                self.conn.rollback()

    def test_legacy_operation_row_cannot_be_reused_for_mismatched_draw_after_migration(self):
        # Recreate the pre-enforcement schema and insert the legacy operation row.
        self.conn.execute("DROP SCHEMA ulpa_lane CASCADE")
        self.conn.commit()
        self.conn.execute(BASE_SQL)
        meter, epoch, operation = uid(), uid(), uid()
        self.conn.execute(
            """INSERT INTO ulpa_lane.lane_meter
               (meter_id, account_id, lane_id, provider_id, unit, epoch_id, granted_units)
               VALUES (%s,'legacy-account','legacy-lane','openai','tokens',%s,500)""",
            (meter, epoch),
        )
        self.conn.execute(
            """INSERT INTO ulpa_lane.operation
               (operation_id, account_id, lane_id, provider_id, unit, meter_id, epoch_id, idempotency_key)
               VALUES (%s,'legacy-account','legacy-lane','openai','tokens',%s,%s,'legacy-op')""",
            (operation, meter, epoch),
        )
        legacy_draw = uid()
        self.conn.execute(
            """INSERT INTO ulpa_lane.usage_draw
               (draw_id, operation_id, meter_id, account_id, lane_id, provider_id,
                unit, epoch_id, request_key, amount)
               VALUES (%s,%s,%s,'legacy-account','legacy-lane','anthropic',
                       'tokens',%s,'legacy-pre-constraint',7)""",
            (legacy_draw, operation, meter, epoch),
        )
        self.conn.commit()  # legacy operation and mismatched draw are durable before composite constraints
        self.conn.execute(ENFORCEMENT_SQL)
        self.conn.commit()
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM ulpa_lane.usage_draw WHERE draw_id=%s", (legacy_draw,)
        ).fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM ulpa_lane.usage_draw_quarantine WHERE draw_id=%s", (legacy_draw,)
        ).fetchone()[0], 1)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM ulpa_lane.scar_event WHERE draw_id=%s AND event_type='LEGACY_USAGE_DRAW_QUARANTINED'",
            (legacy_draw,),
        ).fetchone()[0], 1)
        with self.assertRaises(errors.ForeignKeyViolation):
            self.conn.execute(
                """INSERT INTO ulpa_lane.usage_draw
                   (draw_id, operation_id, meter_id, account_id, lane_id, provider_id,
                    unit, epoch_id, request_key, amount)
                   VALUES (%s,%s,%s,'legacy-account','legacy-lane','anthropic',
                           'tokens',%s,'legacy-replay',1)""",
                (uid(), operation, meter, epoch),
            )
        self.conn.rollback()

    def test_draw_and_scar_are_atomic_when_scar_insert_fails(self):
        self.conn.execute("""
          CREATE FUNCTION ulpa_lane.test_fail_scar() RETURNS trigger LANGUAGE plpgsql AS $$
          BEGIN RAISE EXCEPTION 'injected SCAR storage failure'; END; $$;
          CREATE TRIGGER test_fail_scar BEFORE INSERT ON ulpa_lane.scar_event
          FOR EACH ROW EXECUTE FUNCTION ulpa_lane.test_fail_scar();
        """)
        self.conn.commit()
        with self.assertRaises(psycopg.Error):
            self.draw(self.operation, "atomic-failure", 25)
        self.conn.rollback()
        consumed = self.conn.execute(
            "SELECT consumed_units FROM ulpa_lane.lane_meter WHERE meter_id=%s", (self.meter,)
        ).fetchone()[0]
        draws = self.conn.execute("SELECT count(*) FROM ulpa_lane.usage_draw").fetchone()[0]
        self.assertEqual(consumed, 0)
        self.assertEqual(draws, 0)

    def test_idempotent_request_debits_once_and_rejects_changed_amount(self):
        first = self.draw(self.operation, "same-request", 125)
        self.conn.commit()
        replay = self.draw(self.operation, "same-request", 125)
        self.conn.commit()
        self.assertEqual(first, replay)
        self.assertEqual(
            self.conn.execute("SELECT consumed_units FROM ulpa_lane.lane_meter WHERE meter_id=%s",
                              (self.meter,)).fetchone()[0], 125
        )
        with self.assertRaises(errors.UniqueViolation):
            self.draw(self.operation, "same-request", 126)
        self.conn.rollback()

    def test_concurrent_draws_cannot_overspend_meter(self):
        # Two independent PostgreSQL sessions race for a 100-unit meter.
        self.conn.execute("UPDATE ulpa_lane.lane_meter SET granted_units=100 WHERE meter_id=%s",
                          (self.meter,))
        self.conn.commit()
        barrier = threading.Barrier(2)

        def contender(index: int) -> str:
            with psycopg.connect(DSN) as connection:
                barrier.wait(timeout=10)
                try:
                    connection.execute(
                        "SELECT ulpa_lane.draw_usage(%s,%s,60,%s)",
                        (self.operation, f"race-{index}", uid()),
                    )
                    connection.commit()
                    return "COMMITTED"
                except psycopg.Error:
                    connection.rollback()
                    return "REJECTED"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(contender, (1, 2)))
        self.assertCountEqual(outcomes, ["COMMITTED", "REJECTED"])
        self.assertEqual(
            self.conn.execute("SELECT consumed_units FROM ulpa_lane.lane_meter WHERE meter_id=%s",
                              (self.meter,)).fetchone()[0], 60
        )
        self.assertEqual(self.conn.execute("SELECT count(*) FROM ulpa_lane.scar_event").fetchone()[0], 1)

    def test_unit_specific_cold_start_floor(self):
        with self.assertRaises(errors.CheckViolation):
            self.conn.execute(
                """INSERT INTO ulpa_lane.lane_meter
                   (meter_id,account_id,lane_id,provider_id,unit,epoch_id,granted_units)
                   VALUES (%s,'a','l','openai','tokens',%s,99)""", (uid(), uid())
            )
        self.conn.rollback()
        with self.assertRaises(errors.CheckViolation):
            self.conn.execute(
                """INSERT INTO ulpa_lane.lane_meter
                   (meter_id,account_id,lane_id,provider_id,unit,epoch_id,granted_units)
                   VALUES (%s,'a','l','openai','compute_seconds',%s,9)""", (uid(), uid())
            )
        self.conn.rollback()


    def test_retry_honors_retry_after_and_uses_30_second_fallback_without_repinning(self):
        original = self.conn.execute(
            "SELECT account_id,lane_id,provider_id,unit,meter_id,epoch_id FROM ulpa_lane.operation WHERE operation_id=%s",
            (self.operation,),
        ).fetchone()
        fallback = self.conn.execute(
            "SELECT ulpa_lane.schedule_retry(%s,NULL)", (self.operation,)
        ).fetchone()[0]
        self.assertGreaterEqual((fallback - self.conn.execute("SELECT clock_timestamp()").fetchone()[0]).total_seconds(), 29)
        requested = self.conn.execute(
            "SELECT ulpa_lane.schedule_retry(%s,clock_timestamp()+interval '75 seconds')",
            (self.operation,),
        ).fetchone()[0]
        self.assertGreaterEqual((requested - self.conn.execute("SELECT clock_timestamp()").fetchone()[0]).total_seconds(), 74)
        after = self.conn.execute(
            "SELECT account_id,lane_id,provider_id,unit,meter_id,epoch_id FROM ulpa_lane.operation WHERE operation_id=%s",
            (self.operation,),
        ).fetchone()
        self.assertEqual(original, after)
        self.conn.commit()

    def test_provider_handoff_requires_explicit_same_unit_transfer_and_scar(self):
        destination, destination_epoch = self.new_meter(provider="anthropic")
        with self.assertRaises(errors.CheckViolation):
            self.conn.execute(
                """SELECT ulpa_lane.transfer_allowance(%s,%s,%s,%s,%s,%s,'compute_seconds',25,'owner-ref')""",
                (uid(), uid(), self.account, self.lane, self.meter, destination),
            )
        self.conn.rollback()
        transfer_id, event_id = uid(), uid()
        self.conn.execute(
            """SELECT ulpa_lane.transfer_allowance(%s,%s,%s,%s,%s,%s,'tokens',100,'owner-approved-ref')""",
            (transfer_id, event_id, self.account, self.lane, self.meter, destination),
        )
        self.conn.commit()
        source_grant = self.conn.execute(
            "SELECT granted_units FROM ulpa_lane.lane_meter WHERE meter_id=%s", (self.meter,)
        ).fetchone()[0]
        destination_grant = self.conn.execute(
            "SELECT granted_units FROM ulpa_lane.lane_meter WHERE meter_id=%s", (destination,)
        ).fetchone()[0]
        self.assertEqual(source_grant, 900)
        self.assertEqual(destination_grant, 1100)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM ulpa_lane.scar_event WHERE event_id=%s AND event_type='AUTHORIZED_PROVIDER_ALLOWANCE_TRANSFER'",
            (event_id,),
        ).fetchone()[0], 1)

    def test_scheduler_cross_lane_incident_suspends_and_alerts_idempotently(self):
        other_meter, _ = self.new_meter(provider="anthropic", lane="lane-other")
        self.conn.execute(
            "SELECT ulpa_lane.report_cross_lane_attempt(%s,%s,'incident-unique-1',%s::jsonb)",
            (self.operation, other_meter, '{"scheduler":"integration-test"}'),
        )
        self.conn.commit()
        self.conn.execute(
            "SELECT ulpa_lane.report_cross_lane_attempt(%s,%s,'incident-unique-1',%s::jsonb)",
            (self.operation, other_meter, '{"scheduler":"integration-test"}'),
        )
        self.conn.commit()
        self.assertEqual(self.conn.execute(
            "SELECT status FROM ulpa_lane.lane_meter WHERE meter_id=%s", (self.meter,)
        ).fetchone()[0], "SUSPENDED")
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM ulpa_lane.alert_outbox WHERE incident_key='incident-unique-1'"
        ).fetchone()[0], 1)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM ulpa_lane.scar_event WHERE event_type='SEV1_CROSS_LANE_DRAW_CONTAINMENT' AND event_data->>'incident_key'='incident-unique-1'"
        ).fetchone()[0], 1)

    def test_application_role_cannot_write_meter_or_draw_tables_directly(self):
        self.conn.execute("SET ROLE ulpa_app")
        with self.assertRaises(errors.InsufficientPrivilege):
            self.conn.execute("UPDATE ulpa_lane.lane_meter SET consumed_units=1 WHERE meter_id=%s", (self.meter,))
        self.conn.rollback()
        self.conn.execute("SET ROLE ulpa_app")
        with self.assertRaises(errors.InsufficientPrivilege):
            self.conn.execute(
                """INSERT INTO ulpa_lane.usage_draw
                   (draw_id,operation_id,meter_id,account_id,lane_id,provider_id,unit,epoch_id,request_key,amount)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'direct-write',1)""",
                (uid(), self.operation, self.meter, self.account, self.lane, self.provider, self.unit, self.epoch),
            )
        self.conn.rollback()

    def test_queue_release_requires_authorization_and_is_idempotent(self):
        with self.assertRaises(errors.InsufficientPrivilege):
            self.conn.execute("SELECT ulpa_lane.release_queue(%s,%s,'')", (uid(), self.operation))
        self.conn.rollback()
        release = uid()
        self.conn.execute("SELECT ulpa_lane.release_queue(%s,%s,'owner-auth-ref')",
                          (release, self.operation))
        self.conn.commit()
        self.conn.execute("SELECT ulpa_lane.release_queue(%s,%s,'owner-auth-ref')",
                          (release, self.operation))
        self.conn.commit()
        self.assertEqual(self.conn.execute("SELECT count(*) FROM ulpa_lane.queue_release").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
