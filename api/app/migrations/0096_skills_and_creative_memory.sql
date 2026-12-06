-- Executable skills and creative memory (round 4, agent F).
--
--   skill_versions      every version of a skill's tunable surface (prompt
--                       text, examples, thresholds). The manifest version on
--                       disk is the baseline; improvement candidates are rows
--                       with status 'candidate' and only become 'active' after
--                       an explicit owner approval.
--   skill_executions    one row per app.skills.run() call: version, outcome,
--                       duration, model, usage, error. The Pipeline Center
--                       reads its statistics from here.
--   creative_signals    the raw feedback event log (append only): what the
--                       creator said about an idea and the idea's features at
--                       that moment.
--   creative_memory_items   bounded, inspectable, editable memory items.
--   creative_memory_state   clamped per-channel preference weights + version.
--   creative_memory_versions snapshots so any change can be rolled back.
--
-- Additive only: new tables and indexes. Code released before this migration
-- never reads them, and the new code degrades to "not recorded" without them.
CREATE TABLE IF NOT EXISTS skill_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    skill text NOT NULL,
    version text NOT NULL,
    status text NOT NULL DEFAULT 'candidate',
    params jsonb NOT NULL DEFAULT '{}'::jsonb,
    parent_version text,
    proposal jsonb,
    evaluation jsonb,
    review jsonb,
    created_by uuid,
    activated_by uuid,
    activated_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (skill, version)
);
CREATE INDEX IF NOT EXISTS skill_versions_skill_status
    ON skill_versions (skill, status);

CREATE TABLE IF NOT EXISTS skill_executions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    skill text NOT NULL,
    version text NOT NULL,
    purpose text NOT NULL DEFAULT 'production',
    outcome text NOT NULL,
    duration_ms integer NOT NULL DEFAULT 0,
    model text,
    provider_calls integer NOT NULL DEFAULT 0,
    tokens integer NOT NULL DEFAULT 0,
    error text,
    quality jsonb,
    run_id text,
    user_id uuid,
    channel_id uuid,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS skill_executions_skill_created
    ON skill_executions (skill, created_at DESC);

CREATE TABLE IF NOT EXISTS creative_signals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL,
    channel_id uuid,
    idea_id uuid,
    signal text NOT NULL,
    note text,
    features jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS creative_signals_owner
    ON creative_signals (user_id, channel_id, created_at DESC);

CREATE TABLE IF NOT EXISTS creative_memory_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL,
    channel_id uuid,
    kind text NOT NULL,
    text text NOT NULL,
    weight real NOT NULL DEFAULT 0.5,
    source text NOT NULL,
    topic text,
    features jsonb NOT NULL DEFAULT '{}'::jsonb,
    evidence_count integer NOT NULL DEFAULT 1,
    edited boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'active',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS creative_memory_items_owner
    ON creative_memory_items (user_id, channel_id, status, kind);

CREATE TABLE IF NOT EXISTS creative_memory_state (
    user_id uuid NOT NULL,
    channel_key text NOT NULL,
    weights jsonb NOT NULL DEFAULT '{}'::jsonb,
    version integer NOT NULL DEFAULT 0,
    learning_enabled boolean NOT NULL DEFAULT true,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, channel_key)
);

CREATE TABLE IF NOT EXISTS creative_memory_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL,
    channel_key text NOT NULL,
    version integer NOT NULL,
    reason text NOT NULL,
    snapshot jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, channel_key, version)
);
