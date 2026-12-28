-- ULPA Act-Wide Lane Isolation v1.3 — retry, transfer and scheduler containment.
-- A retry changes scheduling metadata only; operation identity remains pinned.
CREATE OR REPLACE FUNCTION ulpa_lane.schedule_retry(
    p_operation_id uuid, p_retry_after timestamptz
) RETURNS timestamptz
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_op ulpa_lane.operation%ROWTYPE;
    v_next timestamptz;
BEGIN
    SELECT * INTO v_op FROM ulpa_lane.operation
     WHERE operation_id = p_operation_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'operation not found' USING ERRCODE = 'P0002'; END IF;
    IF v_op.attempt_count >= v_op.max_attempts - 1 THEN
      UPDATE ulpa_lane.operation SET state = 'FAILED', retry_after = NULL
       WHERE operation_id = p_operation_id;
      RETURN NULL;
    END IF;
    v_next := CASE
      WHEN p_retry_after IS NULL THEN clock_timestamp() + interval '30 seconds'
      ELSE GREATEST(p_retry_after, clock_timestamp())
    END;
    UPDATE ulpa_lane.operation
       SET attempt_count = attempt_count + 1, retry_after = v_next, state = 'QUEUED'
     WHERE operation_id = p_operation_id;
    RETURN v_next;
END;
$$;

-- Provider handoff never carries residual allowance implicitly. Explicit transfer
-- requires the same account/lane/unit, a different provider, an authorization
-- reference, and a SCAR event in the same transaction.
CREATE OR REPLACE FUNCTION ulpa_lane.transfer_allowance(
    p_transfer_id uuid, p_scar_event_id uuid, p_account_id text, p_lane_id text,
    p_source_meter uuid, p_destination_meter uuid, p_unit text,
    p_amount bigint, p_authorization_ref text
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_source ulpa_lane.lane_meter%ROWTYPE;
    v_destination ulpa_lane.lane_meter%ROWTYPE;
    v_floor bigint;
BEGIN
    IF p_amount IS NULL OR p_amount <= 0 OR p_authorization_ref IS NULL
       OR length(p_authorization_ref) NOT BETWEEN 1 AND 300 THEN
      RAISE EXCEPTION 'positive amount and explicit authorization reference required'
        USING ERRCODE = '42501';
    END IF;
    PERFORM 1 FROM ulpa_lane.lane_meter
     WHERE meter_id IN (p_source_meter, p_destination_meter)
     ORDER BY meter_id FOR UPDATE;
    SELECT * INTO v_source FROM ulpa_lane.lane_meter WHERE meter_id = p_source_meter;
    IF NOT FOUND THEN RAISE EXCEPTION 'source meter missing' USING ERRCODE = 'P0002'; END IF;
    SELECT * INTO v_destination FROM ulpa_lane.lane_meter WHERE meter_id = p_destination_meter;
    IF NOT FOUND THEN RAISE EXCEPTION 'destination meter missing' USING ERRCODE = 'P0002'; END IF;
    IF v_source.account_id <> p_account_id OR v_destination.account_id <> p_account_id
       OR v_source.lane_id <> p_lane_id OR v_destination.lane_id <> p_lane_id
       OR v_source.unit <> p_unit OR v_destination.unit <> p_unit
       OR v_source.provider_id = v_destination.provider_id
       OR v_source.status <> 'ACTIVE' OR v_destination.status <> 'ACTIVE' THEN
      RAISE EXCEPTION 'provider transfer identity, unit, or status mismatch'
        USING ERRCODE = '23514';
    END IF;
    v_floor := CASE p_unit WHEN 'tokens' THEN 100 WHEN 'compute_seconds' THEN 10 END;
    IF v_source.granted_units - p_amount < v_floor
       OR v_source.granted_units - v_source.consumed_units < p_amount THEN
      RAISE EXCEPTION 'source transfer would violate floor or exceed residual allowance'
        USING ERRCODE = '22003';
    END IF;
    UPDATE ulpa_lane.lane_meter SET granted_units = granted_units - p_amount
     WHERE meter_id = p_source_meter;
    UPDATE ulpa_lane.lane_meter SET granted_units = granted_units + p_amount
     WHERE meter_id = p_destination_meter;
    INSERT INTO ulpa_lane.scar_event(
      event_id, event_type, operation_id, account_id, lane_id,
      provider_id, unit, amount, event_data
    ) VALUES (
      p_scar_event_id, 'AUTHORIZED_PROVIDER_ALLOWANCE_TRANSFER',
      '00000000-0000-0000-0000-000000000000'::uuid,
      p_account_id, p_lane_id, v_destination.provider_id, p_unit, p_amount,
      jsonb_build_object('source_provider', v_source.provider_id,
                         'destination_provider', v_destination.provider_id,
                         'authorization_ref', p_authorization_ref,
                         'source_meter', p_source_meter,
                         'destination_meter', p_destination_meter)
    );
    INSERT INTO ulpa_lane.provider_transfer(
      transfer_id, account_id, lane_id, source_provider, destination_provider,
      unit, amount, authorization_ref, scar_event_id
    ) VALUES (
      p_transfer_id, p_account_id, p_lane_id, v_source.provider_id,
      v_destination.provider_id, p_unit, p_amount, p_authorization_ref, p_scar_event_id
    );
    RETURN p_transfer_id;
END;
$$;

CREATE OR REPLACE FUNCTION ulpa_lane.report_cross_lane_attempt(
    p_operation_id uuid, p_attempted_meter_id uuid,
    p_incident_key text, p_evidence jsonb
) RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_op ulpa_lane.operation%ROWTYPE;
    v_attempted ulpa_lane.lane_meter%ROWTYPE;
BEGIN
    SELECT * INTO v_op FROM ulpa_lane.operation
     WHERE operation_id = p_operation_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'operation not found' USING ERRCODE = 'P0002'; END IF;
    SELECT * INTO v_attempted FROM ulpa_lane.lane_meter
     WHERE meter_id = p_attempted_meter_id;
    IF NOT FOUND THEN RAISE EXCEPTION 'attempted meter not found' USING ERRCODE = 'P0002'; END IF;
    IF v_op.account_id = v_attempted.account_id
       AND v_op.lane_id = v_attempted.lane_id
       AND v_op.provider_id = v_attempted.provider_id
       AND v_op.unit = v_attempted.unit
       AND v_op.meter_id = v_attempted.meter_id
       AND v_op.epoch_id = v_attempted.epoch_id THEN
      RAISE EXCEPTION 'attempted meter is not cross-lane' USING ERRCODE = '22023';
    END IF;
    PERFORM ulpa_lane.suspend_lane_and_alert(
      p_incident_key, v_op.meter_id,
      jsonb_build_object(
        'operation_id', p_operation_id,
        'expected', jsonb_build_object('account_id',v_op.account_id,'lane_id',v_op.lane_id,
          'provider_id',v_op.provider_id,'unit',v_op.unit,'meter_id',v_op.meter_id),
        'attempted', jsonb_build_object('account_id',v_attempted.account_id,'lane_id',v_attempted.lane_id,
          'provider_id',v_attempted.provider_id,'unit',v_attempted.unit,'meter_id',v_attempted.meter_id),
        'scheduler_evidence', COALESCE(p_evidence, '{}'::jsonb)
      )
    );
END;
$$;

REVOKE ALL ON FUNCTION ulpa_lane.schedule_retry(uuid, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION ulpa_lane.transfer_allowance(uuid, uuid, text, text, uuid, uuid, text, bigint, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION ulpa_lane.report_cross_lane_attempt(uuid, uuid, text, jsonb) FROM PUBLIC;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ulpa_app') THEN
    GRANT USAGE ON SCHEMA ulpa_lane TO ulpa_app;
    GRANT EXECUTE ON FUNCTION ulpa_lane.schedule_retry(uuid, timestamptz) TO ulpa_app;
    GRANT EXECUTE ON FUNCTION ulpa_lane.transfer_allowance(uuid, uuid, text, text, uuid, uuid, text, bigint, text) TO ulpa_app;
    GRANT EXECUTE ON FUNCTION ulpa_lane.report_cross_lane_attempt(uuid, uuid, text, jsonb) TO ulpa_app;
  END IF;
END;
$$;
