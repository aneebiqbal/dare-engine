-- Mission 023: durable production actions.
--
-- The Brain's next-action projection is not work. This table is the work: one
-- row per authorized, idempotent action the Brain (or the creator) asked the
-- durable runner to perform. The job row is the claim; this row is the
-- creator-facing state, its input revision, its result and its failure reason.
CREATE TABLE IF NOT EXISTS production_actions (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idea_id         uuid REFERENCES video_ideas(id) ON DELETE SET NULL,
    action          text NOT NULL,
    input_revision  text NOT NULL DEFAULT '',
    idempotency_key text NOT NULL UNIQUE,
    state           text NOT NULL DEFAULT 'queued',
    attempts        integer NOT NULL DEFAULT 0,
    job_id          uuid,
    result          jsonb,
    error           text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS production_actions_idea_idx
    ON production_actions (idea_id, created_at DESC);
CREATE INDEX IF NOT EXISTS production_actions_state_idx
    ON production_actions (state, updated_at);

-- The Workshop's outcome contract: what the page must actually do, not just
-- what markup it contains. The certification is the bounded browser run.
ALTER TABLE workshop_versions ADD COLUMN IF NOT EXISTS outcome_contract jsonb;
ALTER TABLE workshop_versions ADD COLUMN IF NOT EXISTS certification jsonb;

-- Markers the creator pressed while recording (interesting moment, camera focus,
-- failed attempt). Real timestamps in the real take, not annotations after.
ALTER TABLE studio_recordings ADD COLUMN IF NOT EXISTS marks jsonb;

-- The moments workspace stores the creator's decision on each detected window.
ALTER TABLE studio_candidates ADD COLUMN IF NOT EXISTS decision text;
ALTER TABLE studio_candidates ADD COLUMN IF NOT EXISTS note text;
ALTER TABLE studio_candidates ADD COLUMN IF NOT EXISTS decided_at timestamptz;

-- Alternative openings are proposed from real source ranges and chosen once.
CREATE TABLE IF NOT EXISTS idea_openings (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id         uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recording_id    uuid NOT NULL REFERENCES studio_recordings(id) ON DELETE CASCADE,
    label           text NOT NULL,
    start_seconds   double precision NOT NULL,
    end_seconds     double precision NOT NULL,
    rationale       text NOT NULL DEFAULT '',
    evidence        jsonb NOT NULL DEFAULT '{}',
    chosen          boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    chosen_at       timestamptz
);

CREATE INDEX IF NOT EXISTS idea_openings_idea_idx
    ON idea_openings (idea_id, created_at DESC);