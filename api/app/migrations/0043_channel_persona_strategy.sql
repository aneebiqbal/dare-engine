-- Per-channel persona and strategy, versioned.
--
-- A creator can run more than one channel, and each channel needs its own
-- audience, expertise and editorial plan. The user-level creator_profiles row
-- stays as the fallback; these columns are the channel's own answer, and every
-- save appends an immutable version instead of overwriting history.
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS persona jsonb NOT NULL DEFAULT '{}';
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS strategy jsonb NOT NULL DEFAULT '{}';
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS persona_version integer NOT NULL DEFAULT 0;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS strategy_version integer NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS creator_channel_versions (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    kind       text NOT NULL CHECK (kind IN ('persona', 'strategy')),
    version    integer NOT NULL,
    payload    jsonb NOT NULL,
    created_by uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel_id, kind, version)
);
CREATE INDEX IF NOT EXISTS creator_channel_versions_channel_idx
    ON creator_channel_versions (channel_id, kind, version DESC);
