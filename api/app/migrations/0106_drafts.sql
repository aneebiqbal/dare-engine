-- Automatic first draft (Mission 015).
--
-- A draft is a real, playable assembly of the creator's own footage, built
-- deterministically from a persisted editing plan. The plan is the source of
-- truth: every timeline item names its source recording, the source window, the
-- timeline window, the caption and the narration. Rendering from the plan is
-- reproducible, and a creator edit is a new plan version rather than a re-guess.
--
-- Nothing here stores a substitute for footage. `state='failed'` plus `error`
-- records why no video could be produced; a draft row is only `ready` when the
-- rendered file exists and was probed.
CREATE TABLE IF NOT EXISTS drafts (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id          uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan             jsonb NOT NULL,
    state            text NOT NULL DEFAULT 'pending'
                     CHECK (state IN ('pending', 'ready', 'failed')),
    video_key        text,
    captions_key     text,
    duration_seconds double precision,
    error            text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS drafts_idea_idx ON drafts (idea_id, created_at DESC);
CREATE INDEX IF NOT EXISTS drafts_user_idx ON drafts (user_id, created_at DESC);
