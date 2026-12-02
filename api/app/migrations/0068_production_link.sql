-- Link a production project to the approved idea it came from. This is a link,
-- not a second lifecycle: the canonical production lifecycle stays on
-- video_ideas. The partial unique index makes "start production" idempotent, so
-- repeated clicks cannot create duplicate projects for one idea.
ALTER TABLE projects
  ADD COLUMN IF NOT EXISTS channel_id uuid
    REFERENCES creator_channels(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS idea_id uuid
    REFERENCES video_ideas(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS idea_version integer,
  ADD COLUMN IF NOT EXISTS script_version integer;

CREATE UNIQUE INDEX IF NOT EXISTS projects_one_per_idea_idx
  ON projects (idea_id) WHERE idea_id IS NOT NULL;
