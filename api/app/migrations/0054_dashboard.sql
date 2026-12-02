-- Dashboard read model: per-user seen state and the indexes its two statements
-- are shaped for. Additive only.
--
-- Honest note on the indexes: at the time of writing the dev tables are tiny
-- (video_ideas 17 rows, research_runs 89, jobs 101, audit_log 750) and the
-- planner answers the dashboard statement in ~3 ms with sequential scans. It
-- will not choose these until the tables grow; they exist so the plan stays
-- flat when they do. Already covered and therefore NOT added again:
--   research_runs (status, created_at DESC)  -- serves the active-run filter
--   video_ideas (channel_id)                 -- serves the per-channel counts
--   jobs (state, available_at)               -- serves the active-job filter

CREATE TABLE IF NOT EXISTS idea_seen (
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idea_id uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    seen_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, idea_id)
);
-- The cascade from video_ideas looks rows up by idea alone.
CREATE INDEX IF NOT EXISTS idea_seen_idea_idx ON idea_seen (idea_id);

-- Feed and dashboard ordering is always (created_at DESC, id DESC); the feed
-- pages by keyset on the same pair.
CREATE INDEX IF NOT EXISTS video_ideas_created_idx
    ON video_ideas (created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS video_ideas_channel_created_idx
    ON video_ideas (channel_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS video_ideas_owner_created_idx
    ON video_ideas (owner_id, created_at DESC, id DESC);
-- Partial idea count of an active run.
CREATE INDEX IF NOT EXISTS video_ideas_run_idx
    ON video_ideas (run_id) WHERE run_id IS NOT NULL;

-- Per-channel last research time and active-run count.
CREATE INDEX IF NOT EXISTS research_runs_channel_created_idx
    ON research_runs (channel_id, created_at DESC) WHERE channel_id IS NOT NULL;

-- The activity poll reads only queued/running jobs, newest first.
CREATE INDEX IF NOT EXISTS jobs_active_updated_idx
    ON jobs (updated_at DESC) WHERE state IN ('queued', 'running');

-- A parked run's pending inference job is recorded only in the audit trail.
CREATE INDEX IF NOT EXISTS audit_log_research_waiting_idx
    ON audit_log (target_id, created_at DESC) WHERE action = 'research.waiting';
