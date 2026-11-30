-- Creator-channel scoping: each channel gets its own research brief and idea
-- ownership, so one creator can run separate channels without cross-contamination.
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS channel_id uuid;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS channel_id uuid;
CREATE INDEX IF NOT EXISTS video_ideas_channel_idx ON video_ideas (channel_id);
