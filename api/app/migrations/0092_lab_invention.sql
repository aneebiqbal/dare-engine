-- Creative Invention Lab (Agent D).
--
-- A lab run is a bounded, durable job: it generates a pool of candidate
-- premises, applies deterministic originality/breadth gates, runs the critic
-- and selects the strongest 4-5. Concepts live in their own table so the lab
-- never overwrites a stored video idea. Rejected candidates are kept too, with
-- their written reasons, so a run can show why an idea was refused.
CREATE TABLE IF NOT EXISTS lab_runs (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_id    uuid NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    user_id     uuid,
    mode        text NOT NULL DEFAULT 'daily',
    steer       jsonb NOT NULL DEFAULT '{}',
    status      text NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued', 'running', 'done', 'failed', 'cancelled')),
    stage       text,
    detail      text,
    counters    jsonb NOT NULL DEFAULT '{}',
    reasons     jsonb NOT NULL DEFAULT '{}',
    job_id      uuid,
    created_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE INDEX IF NOT EXISTS lab_runs_topic_idx ON lab_runs (topic_id, created_at DESC);
CREATE INDEX IF NOT EXISTS lab_runs_user_idx ON lab_runs (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS lab_concepts (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id           uuid NOT NULL REFERENCES lab_runs(id) ON DELETE CASCADE,
    topic_id         uuid NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    title            text NOT NULL,
    premise          text NOT NULL DEFAULT '',
    audience         text NOT NULL DEFAULT '',
    reason_to_watch  text NOT NULL DEFAULT '',
    audience_problem text NOT NULL DEFAULT '',
    originality_note text NOT NULL DEFAULT '',
    humor_mechanism  text NOT NULL DEFAULT '',
    twist            text NOT NULL DEFAULT '',
    visual_direction text NOT NULL DEFAULT '',
    viewer_payoff    text NOT NULL DEFAULT '',
    effort           text NOT NULL DEFAULT 'moderate',
    resources        jsonb NOT NULL DEFAULT '[]',
    evidence_ids     jsonb NOT NULL DEFAULT '[]',
    mechanism        text NOT NULL DEFAULT '',
    specialist_notes jsonb NOT NULL DEFAULT '{}',
    status           text NOT NULL DEFAULT 'selected',
    score            integer NOT NULL DEFAULT 0,
    reasons          jsonb NOT NULL DEFAULT '[]',
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS lab_concepts_run_idx ON lab_concepts (run_id, status, score DESC);
CREATE INDEX IF NOT EXISTS lab_concepts_topic_idx ON lab_concepts (topic_id, created_at DESC);
