-- Agent control: a safe pause (symmetric to the existing cancel_requested
-- flag) and live, versioned creator instructions a running pipeline can read
-- at its next checkpoint. No second executor, no new scheduler: these are
-- read by the existing checkpointed loop in intelligence.execute_topic_run.

ALTER TABLE research_runs
    ADD COLUMN IF NOT EXISTS pause_requested boolean NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS research_run_instructions (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id      uuid NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    user_id     uuid NOT NULL,
    text        text NOT NULL,
    applied_at  timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS research_run_instructions_run_idx
    ON research_run_instructions (run_id, created_at);
