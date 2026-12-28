-- ULPA Act-Wide Lane Isolation v1.3 — base schema.
-- Apply 001 then 002 in one migration transaction. PostgreSQL is the authority.
CREATE SCHEMA IF NOT EXISTS ulpa_lane;

CREATE TABLE IF NOT EXISTS ulpa_lane.lane_meter (
    meter_id uuid PRIMARY KEY,
    account_id text NOT NULL CHECK (length(account_id) BETWEEN 1 AND 200),
    lane_id text NOT NULL CHECK (length(lane_id) BETWEEN 1 AND 120),
    provider_id text NOT NULL CHECK (length(provider_id) BETWEEN 1 AND 120),
    unit text NOT NULL CHECK (unit IN ('tokens', 'compute_seconds')),
    epoch_id uuid NOT NULL,
    granted_units bigint NOT NULL CHECK (granted_units > 0),
    consumed_units bigint NOT NULL DEFAULT 0 CHECK (consumed_units >= 0),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'SUSPENDED', 'CLOSED')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (meter_id, account_id, lane_id, provider_id, unit, epoch_id),
    UNIQUE (account_id, lane_id, provider_id, unit, epoch_id),
    CHECK (consumed_units <= granted_units),
    CHECK (
      (unit = 'tokens' AND granted_units >= 100)
      OR (unit = 'compute_seconds' AND granted_units >= 10)
    )
);

CREATE TABLE IF NOT EXISTS ulpa_lane.operation (
    operation_id uuid PRIMARY KEY,
    account_id text NOT NULL,
    lane_id text NOT NULL,
    provider_id text NOT NULL,
    unit text NOT NULL CHECK (unit IN ('tokens', 'compute_seconds')),
    meter_id uuid NOT NULL,
    epoch_id uuid NOT NULL,
    idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 200),
    state text NOT NULL DEFAULT 'QUEUED'
      CHECK (state IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCELLED')),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts integer NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
    retry_after timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (account_id, idempotency_key),
    FOREIGN KEY (meter_id) REFERENCES ulpa_lane.lane_meter(meter_id)
);

-- This intentionally starts with independent foreign keys. Migration 002 adds
-- the composite identity constraint; the integration migration test inserts
-- a legacy row here before applying 002.
CREATE TABLE IF NOT EXISTS ulpa_lane.usage_draw (
    draw_id uuid PRIMARY KEY,
    operation_id uuid NOT NULL REFERENCES ulpa_lane.operation(operation_id),
    meter_id uuid NOT NULL REFERENCES ulpa_lane.lane_meter(meter_id),
    account_id text NOT NULL,
    lane_id text NOT NULL,
    provider_id text NOT NULL,
    unit text NOT NULL CHECK (unit IN ('tokens', 'compute_seconds')),
    epoch_id uuid NOT NULL,
    request_key text NOT NULL,
    amount bigint NOT NULL CHECK (amount > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (account_id, request_key)
);

CREATE TABLE IF NOT EXISTS ulpa_lane.scar_event (
    event_id uuid PRIMARY KEY,
    event_type text NOT NULL,
    operation_id uuid NOT NULL,
    draw_id uuid,
    account_id text NOT NULL,
    lane_id text NOT NULL,
    provider_id text NOT NULL,
    unit text NOT NULL,
    amount bigint,
    event_data jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (draw_id)
);

CREATE TABLE IF NOT EXISTS ulpa_lane.alert_outbox (
    incident_key text PRIMARY KEY,
    severity text NOT NULL CHECK (severity IN ('SEV1', 'SEV2', 'SEV3')),
    account_id text NOT NULL,
    lane_id text NOT NULL,
    provider_id text NOT NULL,
    evidence jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    delivered_at timestamptz
);

CREATE TABLE IF NOT EXISTS ulpa_lane.provider_transfer (
    transfer_id uuid PRIMARY KEY,
    account_id text NOT NULL,
    lane_id text NOT NULL,
    source_provider text NOT NULL,
    destination_provider text NOT NULL,
    unit text NOT NULL CHECK (unit IN ('tokens', 'compute_seconds')),
    amount bigint NOT NULL CHECK (amount > 0),
    authorization_ref text NOT NULL,
    scar_event_id uuid NOT NULL UNIQUE REFERENCES ulpa_lane.scar_event(event_id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (source_provider <> destination_provider)
);

CREATE TABLE IF NOT EXISTS ulpa_lane.queue_release (
    release_id uuid PRIMARY KEY,
    operation_id uuid NOT NULL UNIQUE REFERENCES ulpa_lane.operation(operation_id),
    authorization_ref text NOT NULL,
    released_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE OR REPLACE FUNCTION ulpa_lane.reject_scar_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'SCAR events are append-only' USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS scar_event_immutable ON ulpa_lane.scar_event;
CREATE TRIGGER scar_event_immutable
BEFORE UPDATE OR DELETE ON ulpa_lane.scar_event
FOR EACH ROW EXECUTE FUNCTION ulpa_lane.reject_scar_mutation();
