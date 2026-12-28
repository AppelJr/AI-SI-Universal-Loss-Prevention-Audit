-- ULPA Act-Wide Lane Isolation v1.3 — owner authorization and system-event provenance.
-- Mandatory after 001, 002, and 003; do not start application traffic before 004.
-- No owner key, identity, signature, or allocation is seeded by this migration.
-- The external verifier must validate the signed owner decision and register the
-- verified envelope using the separately provisioned ulpa_owner_verifier role.

BEGIN;

-- System-originated SCAR events are not provider operations. Do not forge an
-- all-zero operation UUID to satisfy the old NOT NULL column.
ALTER TABLE ulpa_lane.scar_event
  ADD COLUMN IF NOT EXISTS system_event_id uuid;

ALTER TABLE ulpa_lane.scar_event
  ALTER COLUMN operation_id DROP NOT NULL;

UPDATE ulpa_lane.scar_event
   SET system_event_id = event_id,
       operation_id = NULL
 WHERE operation_id = '00000000-0000-0000-0000-000000000000'::uuid
   AND system_event_id IS NULL;

ALTER TABLE ulpa_lane.scar_event
  DROP CONSTRAINT IF EXISTS scar_event_exactly_one_origin;

ALTER TABLE ulpa_lane.scar_event
  ADD CONSTRAINT scar_event_exactly_one_origin
  CHECK ((operation_id IS NOT NULL) <> (system_event_id IS NOT NULL));

ALTER TABLE ulpa_lane.scar_event
  ADD CONSTRAINT scar_event_system_event_unique UNIQUE (system_event_id);

CREATE TABLE IF NOT EXISTS ulpa_lane.trusted_owner_key (
  key_id text PRIMARY KEY CHECK (length(key_id) BETWEEN 1 AND 256),
  owner_identity text NOT NULL CHECK (length(owner_identity) BETWEEN 1 AND 256 AND btrim(owner_identity) <> ''),
  algorithm text NOT NULL CHECK (algorithm IN ('ML-DSA-87', 'Ed25519')),
  active boolean NOT NULL DEFAULT true,
  provisioned_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS ulpa_lane.verified_owner_authorization (
  authorization_id uuid PRIMARY KEY,
  action_type text NOT NULL CHECK (
    action_type IN ('PROVIDER_ALLOWANCE_TRANSFER', 'QUEUE_RELEASE')
  ),
  decision text NOT NULL CHECK (decision = 'ACCEPT'),
  account_id text NOT NULL,
  lane_id text NOT NULL,
  provider_id text,
  source_provider text,
  destination_provider text,
  operation_id uuid,
  unit text NOT NULL CHECK (unit IN ('tokens', 'compute_seconds')),
  amount bigint,
  creator_identity text NOT NULL CHECK (length(creator_identity) BETWEEN 1 AND 256 AND btrim(creator_identity) <> ''),
  authorizer_identity text NOT NULL CHECK (length(authorizer_identity) BETWEEN 1 AND 256 AND btrim(authorizer_identity) <> ''),
  provenance_ref text NOT NULL CHECK (length(provenance_ref) BETWEEN 1 AND 512 AND btrim(provenance_ref) <> ''),
  signer_key_id text NOT NULL REFERENCES ulpa_lane.trusted_owner_key(key_id),
  signature_digest text NOT NULL CHECK (length(signature_digest) BETWEEN 32 AND 256),
  companion_key_id text NOT NULL REFERENCES ulpa_lane.trusted_owner_key(key_id),
  companion_signature_digest text NOT NULL CHECK (length(companion_signature_digest) BETWEEN 32 AND 256),
  verifier_id text NOT NULL CHECK (length(verifier_id) BETWEEN 1 AND 256 AND btrim(verifier_id) <> ''),
  verified_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  consumed_at timestamptz,
  CHECK (expires_at > verified_at),
  CHECK (
    (action_type = 'PROVIDER_ALLOWANCE_TRANSFER'
      AND provider_id IS NULL
      AND source_provider IS NOT NULL
      AND destination_provider IS NOT NULL
      AND source_provider <> destination_provider
      AND operation_id IS NULL
      AND amount IS NOT NULL AND amount > 0)
    OR
    (action_type = 'QUEUE_RELEASE'
      AND provider_id IS NOT NULL
      AND source_provider IS NULL
      AND destination_provider IS NULL
      AND operation_id IS NOT NULL
      AND amount IS NULL)
  )
);

CREATE INDEX IF NOT EXISTS verified_owner_authorization_scope_idx
  ON ulpa_lane.verified_owner_authorization
     (action_type, account_id, lane_id, expires_at)
  WHERE consumed_at IS NULL;

REVOKE ALL ON ulpa_lane.trusted_owner_key,
  ulpa_lane.verified_owner_authorization FROM PUBLIC;

DO $roles$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ulpa_app') THEN
    REVOKE ALL ON ulpa_lane.trusted_owner_key,
      ulpa_lane.verified_owner_authorization FROM ulpa_app;
    GRANT USAGE ON SCHEMA ulpa_lane TO ulpa_app;
    GRANT SELECT ON ulpa_lane.lane_meter, ulpa_lane.operation,
      ulpa_lane.scar_event, ulpa_lane.alert_outbox,
      ulpa_lane.provider_transfer, ulpa_lane.queue_release,
      ulpa_lane.trusted_owner_key, ulpa_lane.verified_owner_authorization
      TO ulpa_app;
    REVOKE ALL ON FUNCTION ulpa_lane.transfer_allowance(
      uuid, uuid, text, text, uuid, uuid, text, bigint, text
    ) FROM ulpa_app;
    REVOKE ALL ON FUNCTION ulpa_lane.release_queue(uuid, uuid, text)
      FROM ulpa_app;
  END IF;
  -- The Studio backend uses POSTGRES_USER (default: sovereignty). Grant that
  -- login read-only access as well; the API independently enforces owner scope
  -- and starts every overview transaction READ ONLY.
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sovereignty') THEN
    GRANT USAGE ON SCHEMA ulpa_lane TO sovereignty;
    GRANT SELECT ON ulpa_lane.lane_meter, ulpa_lane.operation,
      ulpa_lane.scar_event, ulpa_lane.alert_outbox,
      ulpa_lane.provider_transfer, ulpa_lane.queue_release,
      ulpa_lane.trusted_owner_key, ulpa_lane.verified_owner_authorization
      TO sovereignty;
  END IF;
  -- Also grant the migration principal read access for environments where it
  -- is the configured Studio database login.
  EXECUTE format('GRANT USAGE ON SCHEMA ulpa_lane TO %I', current_user);
  EXECUTE format(
    'GRANT SELECT ON ulpa_lane.lane_meter, ulpa_lane.operation, ulpa_lane.scar_event, ulpa_lane.alert_outbox, ulpa_lane.provider_transfer, ulpa_lane.queue_release, ulpa_lane.trusted_owner_key, ulpa_lane.verified_owner_authorization TO %I',
    current_user
  );
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ulpa_owner_verifier') THEN
    GRANT USAGE ON SCHEMA ulpa_lane TO ulpa_owner_verifier;
    GRANT SELECT ON ulpa_lane.trusted_owner_key TO ulpa_owner_verifier;
    GRANT INSERT ON ulpa_lane.verified_owner_authorization TO ulpa_owner_verifier;
    REVOKE UPDATE, DELETE, TRUNCATE ON ulpa_lane.verified_owner_authorization
      FROM ulpa_owner_verifier;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ulpa_owner_admin') THEN
    GRANT USAGE ON SCHEMA ulpa_lane TO ulpa_owner_admin;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ulpa_lane.trusted_owner_key
      TO ulpa_owner_admin;
  END IF;
END;
$roles$;

-- A verified transfer requires a trusted active owner key and an exact,
-- unexpired, unused ACCEPT for this account/lane/provider pair/unit/amount.
CREATE OR REPLACE FUNCTION ulpa_lane.transfer_allowance(
    p_transfer_id uuid, p_scar_event_id uuid, p_account_id text, p_lane_id text,
    p_source_meter uuid, p_destination_meter uuid, p_unit text,
    p_amount bigint, p_authorization_id uuid
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_source ulpa_lane.lane_meter%ROWTYPE;
    v_destination ulpa_lane.lane_meter%ROWTYPE;
    v_auth ulpa_lane.verified_owner_authorization%ROWTYPE;
    v_floor bigint;
BEGIN
    IF p_amount IS NULL OR p_amount <= 0 OR p_authorization_id IS NULL THEN
      RAISE EXCEPTION 'positive amount and verified owner authorization required'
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

    SELECT * INTO v_auth
      FROM ulpa_lane.verified_owner_authorization
     WHERE authorization_id = p_authorization_id
     FOR UPDATE;
    IF NOT FOUND
       OR v_auth.action_type <> 'PROVIDER_ALLOWANCE_TRANSFER'
       OR v_auth.decision <> 'ACCEPT'
       OR v_auth.account_id <> p_account_id
       OR v_auth.lane_id <> p_lane_id
       OR v_auth.source_provider <> v_source.provider_id
       OR v_auth.destination_provider <> v_destination.provider_id
       OR v_auth.unit <> p_unit
       OR v_auth.amount <> p_amount
       OR v_auth.provider_id IS NOT NULL
       OR v_auth.operation_id IS NOT NULL
       OR v_auth.consumed_at IS NOT NULL
       OR v_auth.verified_at > clock_timestamp()
       OR v_auth.expires_at <= clock_timestamp()
       OR NOT EXISTS (
         SELECT 1 FROM ulpa_lane.trusted_owner_key k
          WHERE k.key_id = v_auth.signer_key_id
            AND k.owner_identity = v_auth.authorizer_identity
            AND k.algorithm = 'ML-DSA-87'
            AND k.active = true
       )
       OR NOT EXISTS (
         SELECT 1 FROM ulpa_lane.trusted_owner_key k
          WHERE k.key_id = v_auth.companion_key_id
            AND k.owner_identity = v_auth.authorizer_identity
            AND k.algorithm = 'Ed25519'
            AND k.active = true
       ) THEN
      RAISE EXCEPTION 'owner authorization missing, expired, consumed, untrusted, or out of scope'
        USING ERRCODE = '42501';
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
      event_id, event_type, operation_id, system_event_id, account_id, lane_id,
      provider_id, unit, amount, event_data
    ) VALUES (
      p_scar_event_id, 'AUTHORIZED_PROVIDER_ALLOWANCE_TRANSFER',
      NULL, p_scar_event_id, p_account_id, p_lane_id,
      v_destination.provider_id, p_unit, p_amount,
      jsonb_build_object(
        'source_provider', v_source.provider_id,
        'destination_provider', v_destination.provider_id,
        'authorization_id', p_authorization_id,
        'creator_identity', v_auth.creator_identity,
        'authorizer_identity', v_auth.authorizer_identity,
        'provenance_ref', v_auth.provenance_ref,
        'signer_key_id', v_auth.signer_key_id,
        'signature_digest', v_auth.signature_digest,
        'companion_key_id', v_auth.companion_key_id,
        'companion_signature_digest', v_auth.companion_signature_digest,
        'verifier_id', v_auth.verifier_id,
        'source_meter', p_source_meter,
        'destination_meter', p_destination_meter
      )
    );

    INSERT INTO ulpa_lane.provider_transfer(
      transfer_id, account_id, lane_id, source_provider, destination_provider,
      unit, amount, authorization_ref, scar_event_id
    ) VALUES (
      p_transfer_id, p_account_id, p_lane_id, v_source.provider_id,
      v_destination.provider_id, p_unit, p_amount,
      p_authorization_id::text, p_scar_event_id
    );

    UPDATE ulpa_lane.verified_owner_authorization
       SET consumed_at = clock_timestamp()
     WHERE authorization_id = p_authorization_id;
    RETURN p_transfer_id;
END;
$$;

-- Replace the legacy text-reference entry point. It is revoked from the
-- application role so a non-empty string can never authorize a transfer.
REVOKE ALL ON FUNCTION ulpa_lane.transfer_allowance(
  uuid, uuid, text, text, uuid, uuid, text, bigint, text
) FROM PUBLIC;
REVOKE ALL ON FUNCTION ulpa_lane.transfer_allowance(
  uuid, uuid, text, text, uuid, uuid, text, bigint, uuid
) FROM PUBLIC;

-- Rebuild containment event with a first-class system event ID.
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
    v_event_id uuid := gen_random_uuid();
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
      event_id, event_type, operation_id, system_event_id, account_id, lane_id,
      provider_id, unit, event_data
    ) VALUES (
      v_event_id, 'SEV1_CROSS_LANE_DRAW_CONTAINMENT',
      NULL, v_event_id, v_meter.account_id, v_meter.lane_id,
      v_meter.provider_id, v_meter.unit,
      jsonb_build_object('incident_key', p_incident_key,
                         'evidence', COALESCE(p_evidence, '{}'::jsonb))
    ) ON CONFLICT DO NOTHING;
END;
$$;

-- Queue release also consumes a verified, exact-scope owner ACCEPT.
CREATE OR REPLACE FUNCTION ulpa_lane.release_queue(
    p_release_id uuid, p_operation_id uuid, p_authorization_id uuid
) RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, ulpa_lane
AS $$
DECLARE
    v_op ulpa_lane.operation%ROWTYPE;
    v_meter ulpa_lane.lane_meter%ROWTYPE;
    v_auth ulpa_lane.verified_owner_authorization%ROWTYPE;
BEGIN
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

    SELECT * INTO v_auth
      FROM ulpa_lane.verified_owner_authorization
     WHERE authorization_id = p_authorization_id
     FOR UPDATE;
    IF NOT FOUND
       OR v_auth.action_type <> 'QUEUE_RELEASE'
       OR v_auth.decision <> 'ACCEPT'
       OR v_auth.account_id <> v_op.account_id
       OR v_auth.lane_id <> v_op.lane_id
       OR v_auth.provider_id <> v_op.provider_id
       OR v_auth.operation_id <> v_op.operation_id
       OR v_auth.unit <> v_op.unit
       OR v_auth.amount IS NOT NULL
       OR v_auth.consumed_at IS NOT NULL
       OR v_auth.expires_at <= clock_timestamp()
       OR v_auth.verified_at > clock_timestamp()
       OR v_auth.signer_key_id = v_auth.companion_key_id
       OR NOT EXISTS (
         SELECT 1 FROM ulpa_lane.trusted_owner_key k
          WHERE k.key_id = v_auth.signer_key_id
            AND k.owner_identity = v_auth.authorizer_identity
            AND k.algorithm = 'ML-DSA-87'
            AND k.active = true
       )
       OR NOT EXISTS (
         SELECT 1 FROM ulpa_lane.trusted_owner_key k
          WHERE k.key_id = v_auth.companion_key_id
            AND k.owner_identity = v_auth.authorizer_identity
            AND k.algorithm = 'Ed25519'
            AND k.active = true
       ) THEN
      RAISE EXCEPTION 'queue release owner authorization missing, expired, consumed, untrusted, or out of scope'
        USING ERRCODE = '42501';
    END IF;

    INSERT INTO ulpa_lane.queue_release(release_id, operation_id, authorization_ref)
    VALUES (p_release_id, p_operation_id, p_authorization_id::text)
    ON CONFLICT (operation_id) DO NOTHING;

    UPDATE ulpa_lane.verified_owner_authorization
       SET consumed_at = clock_timestamp()
     WHERE authorization_id = p_authorization_id;
    RETURN p_release_id;
END;
$$;

REVOKE ALL ON FUNCTION ulpa_lane.release_queue(uuid, uuid, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION ulpa_lane.release_queue(uuid, uuid, uuid) FROM PUBLIC;

DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ulpa_app') THEN
    GRANT EXECUTE ON FUNCTION ulpa_lane.transfer_allowance(
      uuid, uuid, text, text, uuid, uuid, text, bigint, uuid
    ) TO ulpa_app;
    GRANT EXECUTE ON FUNCTION ulpa_lane.release_queue(uuid, uuid, uuid)
      TO ulpa_app;
  END IF;
END;
$grants$;

COMMIT;
