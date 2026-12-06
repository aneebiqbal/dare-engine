-- Persistent creator-intelligence corpus (mandate §3): `evidence_items` keeps
-- its topic-scoped role, and gains the fields a reusable knowledge index needs.
--
-- Additive only. A row may now belong to a channel rather than a topic (a
-- reference video, a saved experiment, creator feedback), so `topic_id` becomes
-- nullable; existing rows and code paths are unchanged. Full-text search uses
-- PostgreSQL's own tsvector/GIN — no second database, no embedding service.
--
-- Deduplication is by URL (existing `fingerprint`) and by content hash: the same
-- article reached through two URLs is one item, updated in place.

ALTER TABLE evidence_items ALTER COLUMN topic_id DROP NOT NULL;

ALTER TABLE evidence_items
    ADD COLUMN IF NOT EXISTS kind                text,
    ADD COLUMN IF NOT EXISTS content             text,
    ADD COLUMN IF NOT EXISTS content_hash        text,
    ADD COLUMN IF NOT EXISTS source_name         text,
    ADD COLUMN IF NOT EXISTS author              text,
    ADD COLUMN IF NOT EXISTS language            text,
    ADD COLUMN IF NOT EXISTS access_limitations  text,
    -- When the thing itself was published/observed, as opposed to when we
    -- retrieved it. Age must be truthful, so the two are never conflated.
    ADD COLUMN IF NOT EXISTS observed_at         timestamptz,
    ADD COLUMN IF NOT EXISTS clipdesk_channel_id uuid
        REFERENCES creator_channels(id) ON DELETE SET NULL;

-- Same words, different URL: one row, refreshed provenance.
CREATE UNIQUE INDEX IF NOT EXISTS evidence_content_hash_idx
    ON evidence_items (content_hash) WHERE content_hash IS NOT NULL;

CREATE INDEX IF NOT EXISTS evidence_channel_recent_idx
    ON evidence_items (clipdesk_channel_id, retrieved_at DESC)
    WHERE clipdesk_channel_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS evidence_kind_recent_idx
    ON evidence_items (kind, retrieved_at DESC) WHERE kind IS NOT NULL;

-- English-language retrieval over title, summary and extracted body. Generated,
-- so it can never drift from the columns it indexes.
ALTER TABLE evidence_items
    ADD COLUMN IF NOT EXISTS search_vector tsvector
    GENERATED ALWAYS AS (
        to_tsvector('english',
            coalesce(title, '') || ' ' ||
            coalesce(summary, '') || ' ' ||
            coalesce(content, ''))
    ) STORED;

CREATE INDEX IF NOT EXISTS evidence_search_idx
    ON evidence_items USING GIN (search_vector);
