-- Story treatments (Agent E/I, 2026-12-04).
--
--   story_treatments  one immutable row per regeneration of an idea's story
--                    treatment. A regeneration appends a version; no row is
--                    ever rewritten, so a production book can bind the exact
--                    version it printed in its footer.
--
--   fallback          true when the model call failed and the stored payload is
--                    the deterministic structural outline, not a generated
--                    treatment. A fallback is never presented as a real one.
--   source            'model' | 'derived_structure'.
--   model_error       the real reason a generation failed, so a failure
--                    surfaces instead of disappearing.
--
-- Additive only: a new table, no change to any existing table. Code released
-- before this migration never reads it.
CREATE TABLE IF NOT EXISTS story_treatments (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id      uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    version      integer NOT NULL,
    payload      jsonb NOT NULL,
    fallback     boolean NOT NULL DEFAULT false,
    source       text NOT NULL DEFAULT 'model',
    model_error  text,
    created_by   uuid,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (idea_id, version)
);
CREATE INDEX IF NOT EXISTS story_treatments_idea_version
    ON story_treatments (idea_id, version DESC);
