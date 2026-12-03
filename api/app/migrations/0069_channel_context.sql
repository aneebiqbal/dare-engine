-- Versioned channel context (see api/app/channel_context.py).
--
-- The audit writes one provenance-tagged document per run; creator edits are
-- new versions too. It reuses the append-only creator_channel_versions table,
-- so the kind check is widened to admit 'context'. Additive: no existing row
-- or column changes meaning.
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS context jsonb NOT NULL DEFAULT '{}';
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS context_version integer NOT NULL DEFAULT 0;
-- The latest audit's visible state: running/done/failed, stage, timings.
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS context_audit jsonb NOT NULL DEFAULT '{}';

ALTER TABLE creator_channel_versions DROP CONSTRAINT IF EXISTS creator_channel_versions_kind_check;
ALTER TABLE creator_channel_versions ADD CONSTRAINT creator_channel_versions_kind_check
    CHECK (kind IN ('persona', 'strategy', 'context'));
