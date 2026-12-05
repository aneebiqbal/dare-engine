-- Video discovery v2 (mandate §2/§3): which search strategy found each
-- reference, the topic terms it matched (the honest relevance signal rather
-- than a guessed score), and the per-topic research brief the creative engine
-- reads. Additive only: no existing table, column, constraint or index is
-- changed. Older code never reads the new columns.
--
-- `discovered_videos` already holds the reference; the strategy and matched
-- terms explain *why* it is in the set, which is what the Discover workspace
-- and the originality check need.
--
-- `research_briefs` is the structured summary of one topic's video evidence:
-- video landscape, channel landscape, existing formats, repeated premises,
-- underexplored questions, audience problems, creative opportunities and the
-- evidence limitations. One row per topic, updated in place.

ALTER TABLE discovered_videos
    ADD COLUMN IF NOT EXISTS strategy     text,
    ADD COLUMN IF NOT EXISTS matched_terms text[] NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS research_briefs (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_id           uuid NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    clipdesk_channel_id uuid REFERENCES creator_channels(id) ON DELETE SET NULL,
    payload            jsonb NOT NULL,
    counts             jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (topic_id)
);
CREATE INDEX IF NOT EXISTS research_briefs_channel_idx
    ON research_briefs (clipdesk_channel_id);
