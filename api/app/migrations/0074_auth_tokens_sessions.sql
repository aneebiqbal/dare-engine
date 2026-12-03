-- Email verification, self-service password reset, an email outbox (no real
-- delivery) and session metadata (additive, idempotent).

-- --- email verification state ---------------------------------------------
-- Accounts that existed before this migration were created by invite or by an
-- admin; they are marked verified with source 'grandfathered' so nobody is
-- locked out. The backfill runs only in the same statement that creates the
-- column, so re-running this file never verifies a newer, unverified account.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema = current_schema() AND table_name = 'users'
           AND column_name = 'email_verified_at'
    ) THEN
        ALTER TABLE users ADD COLUMN email_verified_at timestamptz;
        ALTER TABLE users ADD COLUMN email_verified_via text;
        UPDATE users SET email_verified_at = created_at,
                         email_verified_via = 'grandfathered'
         WHERE email IS NOT NULL;
    END IF;
END $$;
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_via text;

-- One-time verification links. Only a SHA-256 of the token is stored.
CREATE TABLE IF NOT EXISTS email_verifications (
    token_hash text PRIMARY KEY,
    user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    email      text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours',
    used_at    timestamptz,
    request_ip text
);
CREATE INDEX IF NOT EXISTS email_verifications_user_idx
    ON email_verifications (user_id, created_at DESC);

-- Self-service resets reuse password_resets (created_by NULL = self-service).
ALTER TABLE password_resets ADD COLUMN IF NOT EXISTS request_ip text;
CREATE INDEX IF NOT EXISTS password_resets_user_idx
    ON password_resets (user_id, created_at DESC);

-- --- email outbox ----------------------------------------------------------
-- Nothing is sent: no SMTP or provider is configured. Messages are written
-- here and shown in the development viewer (dev only) and the admin outbox.
-- Bodies can hold one-time links, so rows are purged after expires_at.
CREATE TABLE IF NOT EXISTS email_outbox (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    to_email   text NOT NULL,
    user_id    uuid REFERENCES users(id) ON DELETE CASCADE,
    template   text NOT NULL,
    subject    text NOT NULL,
    body_text  text NOT NULL,
    status     text NOT NULL DEFAULT 'queued',
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours'
);
CREATE INDEX IF NOT EXISTS email_outbox_created_idx ON email_outbox (created_at DESC);
CREATE INDEX IF NOT EXISTS email_outbox_to_idx ON email_outbox (lower(to_email), created_at DESC);

-- --- session metadata ------------------------------------------------------
-- id: a stable, non-secret handle for "revoke this session" (the primary key
-- is the token HMAC, which must never leave the server).
-- ip: stored truncated (IPv4 /24, IPv6 /48), enough to recognise a network.
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS id uuid DEFAULT gen_random_uuid();
UPDATE sessions SET id = gen_random_uuid() WHERE id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS sessions_id_idx ON sessions (id);
CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS last_seen_at timestamptz;
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS user_agent text;
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS ip text;
