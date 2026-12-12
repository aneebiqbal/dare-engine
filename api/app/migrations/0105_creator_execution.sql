-- Creator execution state: the practical answer to "can I film this today?".
--
-- filmability is the deterministic verdict from creator_execution.filmability
-- (score, hard gates, format, time estimates, first action). action_plan is the
-- create-first/narrate-later plan (objective, tools, capture, outcome,
-- conditional branches). recording_profile is the creator's chosen approach and
-- capture medium, so switching approaches never regenerates the idea.
--
-- All three are advisory product state, never a substitute for the stored
-- script/package/claims. They are recomputed from those artifacts.

ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS filmability jsonb;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS action_plan jsonb;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS recording_profile jsonb;

CREATE INDEX IF NOT EXISTS video_ideas_filmability_verdict_idx
    ON video_ideas ((filmability->>'verdict')) WHERE filmability IS NOT NULL;
