-- Manual publication records for a production opportunity.
--
-- Publishing itself is never automatic. A creator records the real outcome
-- (platform, URL, time, script version); Clipdesk never claims a video was
-- published without that record.
CREATE TABLE IF NOT EXISTS publications (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id      uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    platform     text NOT NULL,
    url          text,
    published_at timestamptz,
    version      integer,
    recorded_by  uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS publications_idea_idx ON publications (idea_id, created_at DESC);
