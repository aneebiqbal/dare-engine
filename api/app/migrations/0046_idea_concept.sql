-- Developed production concept on each opportunity.
--
-- A broad subject is not a video. The concept records the audience problem,
-- premise, demonstration, visible result, viewer transformation and the
-- contribution only this creator could make. It is stored separately from the
-- editorial score so creative quality stays a distinct signal.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS concept jsonb NOT NULL DEFAULT '{}';
