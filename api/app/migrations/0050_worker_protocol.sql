-- Authenticated local AI worker protocol.
--
-- A local device initiates an outbound pairing with the cloud control plane and
-- receives a short-lived bearer token. The token is stored only as a hash; the
-- device identity is a fingerprint the operator supplies. Jobs are claimed from
-- the existing queue with a typed capability, a lease and idempotent completion.
-- The cloud never exposes a shell and never grants raw filesystem access.

CREATE TABLE IF NOT EXISTS worker_devices (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name               text NOT NULL,
    fingerprint        text NOT NULL UNIQUE,
    capabilities       jsonb NOT NULL DEFAULT '[]',
    status             text NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending', 'paired', 'revoked')),
    pairing_code       text,
    pairing_expires_at timestamptz,
    paired_at          timestamptz,
    last_seen_at       timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now(),
    revoked_at         timestamptz
);
CREATE INDEX IF NOT EXISTS worker_devices_user_idx ON worker_devices (user_id, status);

CREATE TABLE IF NOT EXISTS worker_tokens (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id    uuid NOT NULL REFERENCES worker_devices(id) ON DELETE CASCADE,
    token_hash   text NOT NULL UNIQUE,
    scopes       jsonb NOT NULL DEFAULT '["worker"]',
    expires_at   timestamptz NOT NULL,
    revoked_at   timestamptz,
    last_used_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS worker_tokens_device_idx ON worker_tokens (device_id);

-- Worker-claimed jobs reuse the canonical queue. These columns are additive.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS worker_device_id uuid;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS lease_expires_at timestamptz;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS result jsonb;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS capability text;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS user_id uuid;
CREATE INDEX IF NOT EXISTS jobs_worker_claim_idx
    ON jobs (state, capability, available_at);
