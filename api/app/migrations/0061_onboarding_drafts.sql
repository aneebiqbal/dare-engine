-- Channel-onboarding progress, kept server-side so a wizard started in one
-- browser or session can be resumed in another. One draft per user; the row is
-- deleted when the channel is finished. Additive only.
CREATE TABLE IF NOT EXISTS onboarding_drafts (
    user_id    uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    state      jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now()
);
