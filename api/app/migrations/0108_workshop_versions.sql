-- Mission 016: the Creative Workshop's generated demonstrations.
--
-- Every generation or revision is a stored, inspectable version. The creator
-- previews before approving; the approved version is the one the recording view
-- uses. A version is served by an unguessable capability token, never by a
-- predictable id, and the HTML is untrusted: it runs only in the creator's
-- browser behind a strict CSP.

CREATE TABLE IF NOT EXISTS workshop_versions (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id      uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    html         text NOT NULL,
    instruction  text,                    -- the revision request, NULL for a first build
    kind         text NOT NULL DEFAULT 'generate',  -- generate | revise
    preview_token text NOT NULL UNIQUE,
    approved     boolean NOT NULL DEFAULT false,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS workshop_versions_idea_idx
    ON workshop_versions (idea_id, created_at DESC);
