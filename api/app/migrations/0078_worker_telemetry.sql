-- Live hardware telemetry from a paired device (Agent B, Execution Center).
-- A bounded ring buffer: the API keeps about 15 minutes per device and deletes
-- older rows on every insert. Additive only: older API builds never read it.
-- `sample` is the sanitized whitelist built by app/telemetry.py; a metric the
-- device could not measure is stored as null, never estimated.
CREATE TABLE IF NOT EXISTS worker_telemetry (
    id          bigserial PRIMARY KEY,
    device_id   uuid NOT NULL REFERENCES worker_devices(id) ON DELETE CASCADE,
    sampled_at  timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    sample      jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS worker_telemetry_device_time
    ON worker_telemetry (device_id, sampled_at DESC);
