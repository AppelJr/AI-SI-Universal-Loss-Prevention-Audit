-- ULPA Act-Wide Lane Isolation v1.3 — enforcement migration.
-- Composite constraints close the independent-FK identity substitution gap.
-- Preserve incompatible pre-migration draws as explicit quarantine evidence.
CREATE TABLE IF NOT EXISTS ulpa_lane.usage_draw_quarantine (
    draw_id uuid PRIMARY KEY,
    legacy_row jsonb NOT NULL,
    quarantine_reason text NOT NULL,
    quarantined_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
INSERT INTO ulpa_lane.usage_draw_quarantine(draw_id, legacy_row, quarantine_reason)
SELECT d.draw_id, to_jsonb(d),
       'legacy draw identity differs from its operation or meter identity'
  FROM ulpa_lane.usage_draw d
  JOIN ulpa_lane.operation o ON o.operation_id = d.operation_id
  JOIN ulpa_lane.lane_meter m ON m.meter_id = d.meter_id
 WHERE d.account_id IS DISTINCT FROM o.account_id
    OR d.lane_id IS DISTINCT FROM o.lane_id
    OR d.provider_id IS DISTINCT FROM o.provider_id
    OR d.unit IS DISTINCT FROM o.unit
    OR d.meter_id IS DISTINCT FROM o.meter_id
    OR d.epoch_id IS DISTINCT FROM o.epoch_id
    OR d.account_id IS DISTINCT FROM m.account_id
    OR d.lane_id IS DISTINCT FROM m.lane_id
    OR d.provider_id IS DISTINCT FROM m.provider_id
    OR d.unit IS DISTINCT FROM m.unit
    OR d.epoch_id IS DISTINCT FROM m.epoch_id
ON CONFLICT (draw_id) DO NOTHING;

INSERT INTO ulpa_lane.scar_event(
  event_id, event_type, operation_id, draw_id, account_id, lane_id,
  provider_id, unit, amount, event_data
)
SELECT gen_random_uuid(), 'LEGACY_USAGE_DRAW_QUARANTINED',
       d.operation_id, d.draw_id, d.account_id, d.lane_id,
       d.provider_id, d.unit, d.amount,
       jsonb_build_object('reason', 'composite identity mismatch', 'migration', '002_lane_identity_enforcement')
  FROM ulpa_lane.usage_draw d
  JOIN ulpa_lane.usage_draw_quarantine q ON q.draw_id = d.draw_id
ON CONFLICT DO NOTHING;

DELETE FROM ulpa_lane.usage_draw d
 USING ulpa_lane.usage_draw_quarantine q
 WHERE q.draw_id = d.draw_id;

ALTER TABLE ulpa_lane.operation
  ADD CONSTRAINT operation_identity_unique
  UNIQUE (operation_id, account_id, lane_id, provider_id, unit, meter_id, epoch_id);

ALTER TABLE ulpa_lane.operation
  ADD CONSTRAINT operation_meter_identity_fk
  FOREIGN KEY (meter_id, account_id, lane_id, provider_id, unit, epoch_id)
  REFERENCES ulpa_lane.lane_meter
    (meter_id, account_id, lane_id, provider_id, unit, epoch_id);

ALTER TABLE ulpa_lane.usage_draw
  ADD CONSTRAINT usage_draw_operation_identity_fk
  FOREIGN KEY (operation_id, account_id, lane_id, provider_id, unit, meter_id, epoch_id)
  REFERENCES ulpa_lane.operation
    (operation_id, account_id, lane_id, provider_id, unit, meter_id, epoch_id);

ALTER TABLE ulpa_lane.usage_draw
  ADD CONSTRAINT usage_draw_meter_identity_fk
  FOREIGN KEY (meter_id, account_id, lane_id, provider_id, unit, epoch_id)
  REFERENCES ulpa_lane.lane_meter
    (meter_id, account_id, lane_id, provider_id, unit, epoch_id);

CREATE UNIQUE INDEX IF NOT EXISTS scar_incident_once
  ON ulpa_lane.scar_event(event_type, (event_data->>'incident_key'))
  WHERE event_type = 'SEV1_CROSS_LANE_DRAW_CONTAINMENT';

CREATE OR REPLACE FUNCTION ulpa_lane.reject_operation_identity_change()
RETURNS trigger LANGUAGE plpgsql AS $operation_identity$
BEGIN
  IF NEW.operation_id IS DISTINCT FROM OLD.operation_id
     OR NEW.account_id IS DISTINCT FROM OLD.account_id
     OR NEW.lane_id IS DISTINCT FROM OLD.lane_id
     OR NEW.provider_id IS DISTINCT FROM OLD.provider_id
     OR NEW.unit IS DISTINCT FROM OLD.unit
     OR NEW.meter_id IS DISTINCT FROM OLD.meter_id
     OR NEW.epoch_id IS DISTINCT FROM OLD.epoch_id
     OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key THEN
    RAISE EXCEPTION 'operation identity is immutable; create a new operation for handoff'
      USING ERRCODE = '55000';
  END IF;
  RETURN NEW;
END;
$operation_identity$;

DROP TRIGGER IF EXISTS operation_identity_immutable ON ulpa_lane.operation;
CREATE TRIGGER operation_identity_immutable
BEFORE UPDATE ON ulpa_lane.operation
FOR EACH ROW EXECUTE FUNCTION ulpa_lane.reject_operation_identity_change();

CREATE OR REPLACE FUNCTION ulpa_lane.draw_usage(
    p_operation_id uuid,
    p_request_key text,
    p_amount bigint,
    p_event_id uuid
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_op ulpa_lane.operation%ROWTYPE;
    v_meter ulpa_lane.lane_meter%ROWTYPE;
    v_existing ulpa_lane.usage_draw%ROWTYPE;
    v_draw_id uuid := gen_random_uuid();
    v_floor bigint;
BEGIN
    IF p_amount IS NULL OR p_amount <= 0 OR p_request_key IS NULL
       OR length(p_request_key) NOT BETWEEN 1 AND 200 THEN
        RAISE EXCEPTION 'invalid draw request' USING ERRCODE = '22023';
    END IF;

    SELECT * INTO v_op
      FROM ulpa_lane.operation
     WHERE operation_id = p_operation_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'operation not found' USING ERRCODE = 'P0002';
    END IF;

    IF v_op.state NOT IN ('QUEUED', 'RUNNING') THEN
        RAISE EXCEPTION 'operation is not eligible for a usage draw' USING ERRCODE = '55000';
    END IF;

    -- Idempotent replay: the same key can only replay the identical draw.
    SELECT * INTO v_existing
      FROM ulpa_lane.usage_draw
     WHERE account_id = v_op.account_id AND request_key = p_request_key;
    IF FOUND THEN
        IF v_existing.operation_id = p_operation_id
           AND v_existing.amount = p_amount
           AND v_existing.provider_id = v_op.provider_id
           AND v_existing.unit = v_op.unit THEN
            RETURN v_existing.draw_id;
        END IF;
        RAISE EXCEPTION 'idempotency key reused with different draw identity or amount'
          USING ERRCODE = '23505';
    END IF;

    SELECT * INTO v_meter
      FROM ulpa_lane.lane_meter
     WHERE meter_id = v_op.meter_id
       AND account_id = v_op.account_id
       AND lane_id = v_op.lane_id
       AND provider_id = v_op.provider_id
       AND unit = v_op.unit
       AND epoch_id = v_op.epoch_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'operation meter identity mismatch' USING ERRCODE = '23503';
    END IF;
    IF v_meter.status <> 'ACTIVE' THEN
        RAISE EXCEPTION 'meter is not active' USING ERRCODE = '55000';
    END IF;

    v_floor := CASE v_meter.unit WHEN 'tokens' THEN 100 WHEN 'compute_seconds' THEN 10 END;
    IF v_meter.granted_units < v_floor THEN
        RAISE EXCEPTION 'meter grant is below unit-specific cold-start floor'
          USING ERRCODE = '23514';
    END IF;
    IF v_meter.consumed_units + p_amount > v_meter.granted_units THEN
        RAISE EXCEPTION 'lane meter allowance exceeded' USING ERRCODE = '22003';
    END IF;

    UPDATE ulpa_lane.lane_meter
       SET consumed_units = consumed_units + p_amount
     WHERE meter_id = v_meter.meter_id;

    INSERT INTO ulpa_lane.usage_draw(
      draw_id, operation_id, meter_id, account_id, lane_id, provider_id,
      unit, epoch_id, request_key, amount
    ) VALUES (
      v_draw_id, v_op.operation_id, v_meter.meter_id, v_op.account_id,
      v_op.lane_id, v_op.provider_id, v_op.unit, v_op.epoch_id,
      p_request_key, p_amount
    );

    -- Same PostgreSQL transaction as the meter debit and draw insert.
    INSERT INTO ulpa_lane.scar_event(
      event_id, event_type, operation_id, draw_id, account_id, lane_id,
      provider_id, unit, amount, event_data
    ) VALUES (
      p_event_id, 'ULPA_USAGE_DRAW', v_op.operation_id, v_draw_id,
      v_op.account_id, v_op.lane_id, v_op.provider_id, v_op.unit,
      p_amount, jsonb_build_object('request_key', p_request_key, 'meter_id', v_meter.meter_id)
    );
    RETURN v_draw_id;
END;
$$;

CREATE OR REPLACE FUNCTION ulpa_lane.suspend_lane_and_alert(
    p_incident_key text,
    p_meter_id uuid,
    p_evidence jsonb
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_meter ulpa_lane.lane_meter%ROWTYPE;
BEGIN
    SELECT * INTO v_meter FROM ulpa_lane.lane_meter
     WHERE meter_id = p_meter_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'meter not found' USING ERRCODE = 'P0002';
    END IF;
    UPDATE ulpa_lane.lane_meter SET status = 'SUSPENDED'
     WHERE meter_id = p_meter_id AND status <> 'SUSPENDED';
    INSERT INTO ulpa_lane.alert_outbox(
      incident_key, severity, account_id, lane_id, provider_id, evidence
    ) VALUES (
      p_incident_key, 'SEV1', v_meter.account_id, v_meter.lane_id,
      v_meter.provider_id, COALESCE(p_evidence, '{}'::jsonb)
    ) ON CONFLICT (incident_key) DO NOTHING;
    INSERT INTO ulpa_lane.scar_event(
      event_id, event_type, operation_id, account_id, lane_id,
      provider_id, unit, event_data
    ) VALUES (
      gen_random_uuid(), 'SEV1_CROSS_LANE_DRAW_CONTAINMENT',
      '00000000-0000-0000-0000-000000000000'::uuid,
      v_meter.account_id, v_meter.lane_id, v_meter.provider_id, v_meter.unit,
      jsonb_build_object('incident_key', p_incident_key, 'evidence', COALESCE(p_evidence, '{}'::jsonb))
    ) ON CONFLICT DO NOTHING;
END;
$$;


-- Queue release requires an explicit authorization reference and a live pinned
-- operation meter. The operation identity is never rewritten during retry.
CREATE OR REPLACE FUNCTION ulpa_lane.release_queue(
    p_release_id uuid, p_operation_id uuid, p_authorization_ref text
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_op ulpa_lane.operation%ROWTYPE;
    v_meter ulpa_lane.lane_meter%ROWTYPE;
BEGIN
    IF p_authorization_ref IS NULL OR length(p_authorization_ref) NOT BETWEEN 1 AND 300 THEN
      RAISE EXCEPTION 'queue release authorization required' USING ERRCODE = '42501';
    END IF;
    SELECT * INTO v_op FROM ulpa_lane.operation
     WHERE operation_id = p_operation_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'operation not found' USING ERRCODE = 'P0002'; END IF;
    SELECT * INTO v_meter FROM ulpa_lane.lane_meter
     WHERE meter_id = v_op.meter_id AND account_id = v_op.account_id
       AND lane_id = v_op.lane_id AND provider_id = v_op.provider_id
       AND unit = v_op.unit AND epoch_id = v_op.epoch_id FOR UPDATE;
    IF NOT FOUND OR v_meter.status <> 'ACTIVE' THEN
      RAISE EXCEPTION 'pinned lane/provider meter unavailable' USING ERRCODE = '55000';
    END IF;
    INSERT INTO ulpa_lane.queue_release(release_id, operation_id, authorization_ref)
    VALUES (p_release_id, p_operation_id, p_authorization_ref)
    ON CONFLICT (operation_id) DO NOTHING;
    RETURN p_release_id;
END;
$$;

REVOKE ALL ON ulpa_lane.lane_meter, ulpa_lane.usage_draw,
  ulpa_lane.scar_event, ulpa_lane.alert_outbox,
  ulpa_lane.provider_transfer, ulpa_lane.queue_release,
  ulpa_lane.usage_draw_quarantine FROM PUBLIC;
REVOKE ALL ON FUNCTION ulpa_lane.draw_usage(uuid, text, bigint, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION ulpa_lane.suspend_lane_and_alert(text, uuid, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION ulpa_lane.release_queue(uuid, uuid, text) FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ulpa_app') THEN
    REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON ulpa_lane.lane_meter,
      ulpa_lane.usage_draw, ulpa_lane.scar_event, ulpa_lane.alert_outbox
      FROM ulpa_app;
    GRANT SELECT ON ulpa_lane.lane_meter, ulpa_lane.operation,
      ulpa_lane.usage_draw, ulpa_lane.scar_event TO ulpa_app;
    GRANT EXECUTE ON FUNCTION ulpa_lane.draw_usage(uuid, text, bigint, uuid) TO ulpa_app;
    GRANT EXECUTE ON FUNCTION ulpa_lane.suspend_lane_and_alert(text, uuid, jsonb) TO ulpa_app;
    GRANT EXECUTE ON FUNCTION ulpa_lane.release_queue(uuid, uuid, text) TO ulpa_app;
  END IF;
END;
$$;
