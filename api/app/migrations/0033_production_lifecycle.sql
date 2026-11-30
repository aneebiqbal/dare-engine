-- Production lifecycle for creator ideas.
--
-- Research stays separate from production: an idea becomes production work
-- only when a creator approves it. Every transition is a persisted row update,
-- so a refresh or restart cannot lose the queue.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS production_status text NOT NULL DEFAULT 'idea';
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS production_notes text;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS checklist jsonb NOT NULL DEFAULT '{}';
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS platform_drafts jsonb NOT NULL DEFAULT '{}';
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS recording_id uuid;
-- The creator whose research produced the idea. Production state is personal;
-- the evidence behind an idea stays shared.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS owner_id uuid;
CREATE INDEX IF NOT EXISTS video_ideas_production_idx
    ON video_ideas (production_status, updated_at DESC);
