-- Lease fencing: every claim gets a unique attempt id. A completion must
-- present the attempt it was issued, so a stale worker that reconnects after
-- its lease expired cannot overwrite a newer valid execution.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS attempt_id uuid;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS attempt integer NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS completed_attempt uuid;
CREATE INDEX IF NOT EXISTS jobs_attempt_idx ON jobs (attempt_id);

-- Pairing brute-force resistance: a device records failed redemption attempts
-- and locks briefly after too many. In-memory counters do not survive replicas.
ALTER TABLE worker_devices ADD COLUMN IF NOT EXISTS pair_attempts integer NOT NULL DEFAULT 0;
ALTER TABLE worker_devices ADD COLUMN IF NOT EXISTS pair_locked_until timestamptz;
