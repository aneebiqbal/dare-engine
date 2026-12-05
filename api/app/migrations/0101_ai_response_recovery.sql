-- Durable outcome of every model reply that outlived the run that asked for it.
--
-- A research run waits for its ideation call only as long as its budget. The
-- device may finish afterwards: the reply is on the job row, but the run has
-- stopped listening. This ledger is the reader's memory: one row per inference
-- job says whether its reply was recovered, why not when it was not, and what
-- it produced. The job id is the primary key, so a reply is never processed
-- twice. No prompt and no model text is copied here.
CREATE TABLE IF NOT EXISTS ai_response_recovery (
    job_id      uuid PRIMARY KEY,
    run_id      uuid,
    topic_id    uuid,
    channel_id  uuid,
    owner_id    uuid,
    task        text NOT NULL,
    model       text,
    -- recovered | nothing_usable | skipped_cancelled | skipped_deleted
    -- | skipped_already_stored | invalid_response
    status      text NOT NULL,
    reason      text,
    candidates_stored integer NOT NULL DEFAULT 0,
    ideas_created     integer NOT NULL DEFAULT 0,
    -- When the run stopped waiting and when the reply landed: the gap is the
    -- measured cost of the deadline, not a guess.
    run_ended_at   timestamptz,
    replied_at     timestamptz,
    recovered_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ai_response_recovery_run_idx ON ai_response_recovery (run_id);
CREATE INDEX IF NOT EXISTS ai_response_recovery_status_idx
    ON ai_response_recovery (status, recovered_at DESC);
