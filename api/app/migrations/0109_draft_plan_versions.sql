-- Editing undo (Mission 017).
--
-- Every plan that produced a draft is kept, so a creator edit can be reversed.
-- The plan is the source of truth for a render; restoring an earlier plan and
-- rendering it again is the undo. Nothing is deleted, so an undo is itself
-- reversible by undoing back.
CREATE TABLE IF NOT EXISTS draft_plan_versions (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id      uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan         jsonb NOT NULL,
    source_draft_id uuid,
    reason       text,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS draft_plan_versions_idea_idx
    ON draft_plan_versions (idea_id, created_at DESC);
