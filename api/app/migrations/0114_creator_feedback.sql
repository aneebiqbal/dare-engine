-- Mission 024: the creator feedback workspace.
--
-- One row per report, associated with the project, the stage and the exact
-- application build. A report is not a preference: it never nudges the learning
-- model on its own. The learning review can read it, and the creator decides.
CREATE TABLE IF NOT EXISTS creator_feedback (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idea_id         uuid REFERENCES video_ideas(id) ON DELETE SET NULL,
    stage           text NOT NULL,
    code            text NOT NULL,
    note            text,
    app_version     text,
    source_digest   text,
    screenshot_key  text,
    screenshot_mime text,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS creator_feedback_user_idx
    ON creator_feedback (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS creator_feedback_idea_idx
    ON creator_feedback (idea_id, created_at DESC);