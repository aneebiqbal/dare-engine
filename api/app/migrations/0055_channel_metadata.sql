-- Channel verification and metadata freshness (additive).
--
-- Everything here is what the public YouTube Data API returned for the
-- channel, plus when it was last retrieved and whether that retrieval worked.
-- A failed refresh keeps the previous values and records the failure; nothing
-- is invented. ownership_state only becomes 'verified' through the OAuth
-- callback, never from a pasted URL.
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS description text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS video_count bigint;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS channel_published_at timestamptz;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS public_url text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS ownership_state text NOT NULL DEFAULT 'unverified';
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS metadata_refreshed_at timestamptz;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS last_refresh_ok_at timestamptz;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS provider_status text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS refresh_error text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS category text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS niches jsonb NOT NULL DEFAULT '[]';

-- Channel identity is the canonical provider id, so a renamed handle still
-- finds the same row.
CREATE INDEX IF NOT EXISTS creator_channels_resolved_idx
    ON creator_channels (profile_id, platform, resolved_id);
