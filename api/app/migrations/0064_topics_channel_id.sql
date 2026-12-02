-- Creator-scoped topics are written by channel_research.ensure_topic().
-- Neon already had this column from earlier drift; keep the migration
-- idempotent so fresh databases and owner-neon stay aligned.

ALTER TABLE topics
  ADD COLUMN IF NOT EXISTS channel_id UUID REFERENCES creator_channels(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS topics_channel_id_idx ON topics (channel_id)
  WHERE channel_id IS NOT NULL;
