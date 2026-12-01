-- Reference channels: competitor, aspirational, peer or format references.
--
-- A reference is not ownership. It records why a channel matters to this
-- creator's strategy, the pillars/formats worth learning from, creator-supplied
-- observations, source attribution and freshness. Nothing here invents
-- analytics the source did not publish.

CREATE TABLE IF NOT EXISTS reference_channels (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id        uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    kind              text NOT NULL CHECK (kind IN (
        'PUBLIC_REFERENCE', 'VERIFIED_CONNECTED',
        'CREATOR_ADDED_REFERENCE', 'SYSTEM_SUGGESTED_REFERENCE')),
    platform          text NOT NULL DEFAULT 'youtube',
    ref               text NOT NULL,
    resolved_id       text,
    resolved_handle   text,
    display_name      text,
    source_url        text,
    avatar_url        text,
    subscriber_count  integer,
    notes             text,
    why_relevant      text,
    content_pillars   jsonb NOT NULL DEFAULT '[]',
    video_formats     jsonb NOT NULL DEFAULT '[]',
    observations      text,
    attribution       text,
    freshness_at      timestamptz,
    archived          boolean NOT NULL DEFAULT false,
    created_by        uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS reference_channels_channel_idx
    ON reference_channels (channel_id, archived, created_at DESC);

CREATE TABLE IF NOT EXISTS reference_videos (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    reference_channel_id uuid NOT NULL REFERENCES reference_channels(id) ON DELETE CASCADE,
    source_url           text NOT NULL,
    title                text,
    note                 text,
    created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS reference_videos_ref_idx
    ON reference_videos (reference_channel_id, created_at DESC);
