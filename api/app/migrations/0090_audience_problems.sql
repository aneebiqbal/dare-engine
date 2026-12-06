-- Audience problem maps (round 4, agent C; contract #3).
--
--   One row per research run: the evidence-backed audience problems the run
--   found for its topic workspace, the swept evidence they cite (short
--   attributed excerpts, links, engagement), the research plan that was used
--   and the sweep's per-source counters. ``problems`` is [] with ``reason``
--   when no evidence states a problem (never invented).
--
-- Additive only: a new table, no foreign keys (deleting a run, topic or
-- channel must not fail on it, and older code never reads it).
CREATE TABLE IF NOT EXISTS audience_problem_maps (
    run_id      uuid PRIMARY KEY,
    topic_id    uuid,
    channel_id  uuid,
    problems    jsonb NOT NULL DEFAULT '[]',
    evidence    jsonb NOT NULL DEFAULT '[]',
    plan        jsonb NOT NULL DEFAULT '{}',
    stats       jsonb NOT NULL DEFAULT '{}',
    reason      text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audience_problem_maps_topic_idx
    ON audience_problem_maps (topic_id, created_at DESC);
CREATE INDEX IF NOT EXISTS audience_problem_maps_channel_idx
    ON audience_problem_maps (channel_id, created_at DESC);
