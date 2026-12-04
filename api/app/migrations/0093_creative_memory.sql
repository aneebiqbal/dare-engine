-- Creative memory: channel-scoped signals so retrieve(channel_id) is real.
-- Additive only. Older rows keep channel_id NULL and still work for user-wide
-- history; new writes set the column.

ALTER TABLE creative_signals
    ADD COLUMN IF NOT EXISTS channel_id uuid REFERENCES creator_channels(id)
        ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS creative_signals_channel_created
    ON creative_signals (channel_id, created_at DESC)
    WHERE channel_id IS NOT NULL AND reversed_at IS NULL;
