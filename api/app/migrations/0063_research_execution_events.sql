-- Structured execution timeline for one research pipeline. Events are append-only
-- facts from the runner; the UI streams or polls them. Never store prompts,
-- credentials or private model reasoning.
CREATE TABLE IF NOT EXISTS research_execution_events (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id       uuid NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    stage        text,
    event_type   text NOT NULL,
    severity     text NOT NULL DEFAULT 'info',
    message      text NOT NULL,
    counters     jsonb,
    model        text,
    worker_id    uuid,
    duration_ms  integer,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS research_execution_events_run_created_idx
    ON research_execution_events (run_id, created_at, id);
