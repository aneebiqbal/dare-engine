-- YouTube-first discovery (mandate §6): the videos and channels a research run
-- actually found, with the query family that surfaced each one and the public
-- metadata needed to reason about it. Additive only: no existing table, column,
-- constraint or index changes. Older code never reads these rows.
--
-- This is the video reference store; `evidence_items` keeps facts, news and
-- audience problems. A video may appear in both (it is evidence too), but the
-- structured fields here — channel, duration, public statistics, format,
-- provenance family — have no home in `evidence_items`.

CREATE TABLE IF NOT EXISTS discovered_videos (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_id           uuid NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    clipdesk_channel_id uuid REFERENCES creator_channels(id) ON DELETE SET NULL,
    video_id           text NOT NULL,
    url                text NOT NULL,
    title              text NOT NULL,
    summary            text,
    youtube_channel_id text,
    channel_title      text,
    thumbnail_url      text,
    published_at       timestamptz,
    duration_seconds   double precision,
    view_count         bigint,
    like_count         bigint,
    comment_count      bigint,
    format             text NOT NULL DEFAULT 'unknown'
                       CHECK (format IN ('long', 'shorts', 'unknown')),
    families           text[] NOT NULL DEFAULT '{}',
    provider           text NOT NULL DEFAULT 'youtube',
    method             text NOT NULL DEFAULT 'search.list',
    retrieved_at       timestamptz NOT NULL DEFAULT now(),
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (topic_id, video_id)
);
CREATE INDEX IF NOT EXISTS discovered_videos_topic_recent_idx
    ON discovered_videos (topic_id, published_at DESC);
CREATE INDEX IF NOT EXISTS discovered_videos_channel_idx
    ON discovered_videos (youtube_channel_id, topic_id);
