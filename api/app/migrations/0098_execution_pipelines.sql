-- round4/G: durable parent pipelines with child steps (additive only).
--
-- A parent pipeline (Channel Intelligence, Topic Research, Video Development,
-- Editing, Learning) is a row here; each child step points at the EXISTING
-- executor's own durable record (a research run, a job, a media pipeline run,
-- an idea's script) through ref_type/ref_id. Nothing here executes work: the
-- coordinator in app/execution.py starts steps through the existing entry
-- points and reads their state back. Old code never reads these tables.

CREATE TABLE IF NOT EXISTS execution_pipelines (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     uuid NOT NULL,
    channel_id  uuid,
    kind        text NOT NULL,
    label       text NOT NULL,
    state       text NOT NULL DEFAULT 'running',
    batch_id    uuid,
    input       jsonb NOT NULL DEFAULT '{}'::jsonb,
    guidance    jsonb NOT NULL DEFAULT '[]'::jsonb,
    error       text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

CREATE INDEX IF NOT EXISTS execution_pipelines_user_idx
    ON execution_pipelines (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS execution_pipelines_batch_idx
    ON execution_pipelines (batch_id) WHERE batch_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS execution_pipelines_live_idx
    ON execution_pipelines (user_id) WHERE state IN ('running', 'paused');

CREATE TABLE IF NOT EXISTS execution_steps (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_id uuid NOT NULL REFERENCES execution_pipelines(id) ON DELETE CASCADE,
    position    int NOT NULL DEFAULT 0,
    key         text NOT NULL,
    label       text NOT NULL,
    action      text NOT NULL,
    depends_on  text[] NOT NULL DEFAULT '{}',
    state       text NOT NULL DEFAULT 'pending',
    ref_type    text,
    ref_id      text,
    params      jsonb NOT NULL DEFAULT '{}'::jsonb,
    checkpoint  jsonb NOT NULL DEFAULT '{}'::jsonb,
    output      jsonb NOT NULL DEFAULT '{}'::jsonb,
    attempts    int NOT NULL DEFAULT 0,
    error       text,
    started_at  timestamptz,
    finished_at timestamptz,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (pipeline_id, key)
);

CREATE INDEX IF NOT EXISTS execution_steps_ref_idx
    ON execution_steps (ref_type, ref_id) WHERE ref_id IS NOT NULL;
