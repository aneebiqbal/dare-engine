-- Self-service device pairing and explicit compute sharing (additive).
--
-- connect_code_hash: SHA-256 of a long one-time connect code issued by
--   POST /me/worker-devices. The device redeems it through POST /worker/connect
--   without knowing a device id, so the code is the lookup key: it is 192 bits
--   of randomness, stored only as a hash, single use and valid for ten minutes.
--
-- shared: the owner allows this device to run jobs for other accounts. There is
--   no workspace/team table in this schema, so "workspace" is defined as the
--   whole deployment (single tenant): every account in this database is a
--   member. Default false = strictly private; only the owner can change it
--   (POST /me/worker-devices/{id}/share) and every change is audit-logged.
ALTER TABLE worker_devices ADD COLUMN IF NOT EXISTS shared boolean NOT NULL DEFAULT false;
ALTER TABLE worker_devices ADD COLUMN IF NOT EXISTS connect_code_hash text;
CREATE UNIQUE INDEX IF NOT EXISTS worker_devices_connect_code_idx
    ON worker_devices (connect_code_hash) WHERE connect_code_hash IS NOT NULL;
