-- Durable deep-research runs.
--
-- Deepening one opportunity used to block an HTTP request for minutes. This row
-- is the durable job state: real progress, a versioned result, cancellation and
-- an honest terminal state. The original idea is never overwritten; a revision
-- is a new immutable script version.

CREATE TABLE IF NOT EXISTS deep_research_runs (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id          uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    job_id           uuid,
    status           text NOT NULL DEFAULT 'queued'
                     CHECK (status IN ('queued', 'running', 'done', 'failed', 'cancelled')),
    stage            text,
    detail           text,
    added            integer NOT NULL DEFAULT 0,
    revised          boolean,
    version          integer,
    sources          jsonb NOT NULL DEFAULT '[]',
    result           jsonb NOT NULL DEFAULT '{}',
    error            text,
    cancel_requested boolean NOT NULL DEFAULT false,
    created_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz
);
CREATE INDEX IF NOT EXISTS deep_research_runs_idea_idx
    ON deep_research_runs (idea_id, created_at DESC);
