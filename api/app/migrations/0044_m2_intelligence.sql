-- M2 intelligence: audience demand signals, research gaps, opportunity angles.
--
-- A demand signal is an observed audience question/problem with full
-- provenance, classified by how directly it evidences demand. It is never
-- inferred from a single article. A research gap records a targeted follow-up
-- the pipeline decided it needed, so the trace is auditable.

CREATE TABLE IF NOT EXISTS demand_signals (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_id          uuid REFERENCES topics(id) ON DELETE CASCADE,
    channel_id        uuid,
    provider          text NOT NULL,
    method            text NOT NULL,
    source_url        text NOT NULL,
    subject           text NOT NULL,
    question          text,
    audience_relevance text,
    classification    text NOT NULL CHECK (classification IN (
        'OBSERVED_DEMAND', 'INDIRECT_DEMAND_SIGNAL',
        'EDITORIAL_HYPOTHESIS', 'INSUFFICIENT_EVIDENCE')),
    evidence          jsonb NOT NULL DEFAULT '{}',
    limitations       text,
    permitted_use     text NOT NULL DEFAULT 'PERMITTED_EDITORIAL_PROCESSING',
    fingerprint       text NOT NULL UNIQUE,
    retrieved_at      timestamptz NOT NULL DEFAULT now(),
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS demand_signals_topic_idx
    ON demand_signals (topic_id, classification);
CREATE INDEX IF NOT EXISTS demand_signals_channel_idx
    ON demand_signals (channel_id, created_at DESC);

CREATE TABLE IF NOT EXISTS research_gaps (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id     uuid NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    round      integer NOT NULL,
    question   text NOT NULL,
    purpose    text NOT NULL,
    status     text NOT NULL DEFAULT 'open',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS research_gaps_run_idx ON research_gaps (run_id, round);

ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS opportunity_type text;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS demand_signal_ids jsonb NOT NULL DEFAULT '[]';
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS angles jsonb NOT NULL DEFAULT '[]';
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS gaps jsonb NOT NULL DEFAULT '[]';
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS qualification jsonb NOT NULL DEFAULT '{}';
