-- Explicit creator feedback: bounded preference learning plus an auditable
-- rejection reason on the idea. Preferences never change external validation.
ALTER TABLE creator_profiles ADD COLUMN IF NOT EXISTS preferences jsonb
  NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS rejection_reason text;
