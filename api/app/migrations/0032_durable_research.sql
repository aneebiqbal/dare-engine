-- Durable research runs.
--
-- A run survives a process restart: completed stages are checkpointed, the
-- worker lease lives on the existing jobs row, and partial ideas are already
-- persisted by the time a later stage fails. Progress reflects completed work,
-- never a timer or a fabricated percentage.
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS cancel_requested boolean NOT NULL DEFAULT false;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS job_id uuid;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS checkpoints jsonb NOT NULL DEFAULT '[]';
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS resumed_from uuid;
CREATE INDEX IF NOT EXISTS research_runs_checkpoints_idx
    ON research_runs (status, created_at DESC);

-- Jobs table: make the lease observable and support an explicit cancel request
-- checked between checkpoints. `stage` already exists from the job queue.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS heartbeat_at timestamptz;
CREATE INDEX IF NOT EXISTS jobs_lease_idx ON jobs (state, available_at);
