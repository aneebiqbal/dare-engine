-- Multiple creative personas per channel. The live intelligence engines still
-- read creator_channels; the active persona is mirrored there. Version history
-- and strategy proposals are scoped by persona_id so switching personas does
-- not collide version numbers or draft/approved rows.

-- A database migrated before 0043 has the *old* single-persona table
-- (id, channel_id, created_by, data, version, active). This file's schema is
-- different, and `CREATE TABLE IF NOT EXISTS` silently no-ops on it, leaving
-- every later statement failing on a column that is not there. Move the legacy
-- table aside rather than losing its rows.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_name = 'channel_personas' AND column_name = 'active')
       AND NOT EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_name = 'channel_personas' AND column_name = 'is_active') THEN
        ALTER TABLE channel_personas RENAME TO channel_personas_legacy;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS channel_personas (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id        uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    name              text NOT NULL,
    persona           jsonb NOT NULL DEFAULT '{}',
    strategy          jsonb NOT NULL DEFAULT '{}',
    persona_version   integer NOT NULL DEFAULT 0,
    strategy_version  integer NOT NULL DEFAULT 0,
    is_active         boolean NOT NULL DEFAULT false,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS channel_personas_channel_idx
    ON channel_personas (channel_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS channel_personas_one_active_idx
    ON channel_personas (channel_id) WHERE is_active;

ALTER TABLE creator_channels
    ADD COLUMN IF NOT EXISTS active_persona_id uuid
    REFERENCES channel_personas(id) ON DELETE SET NULL;

ALTER TABLE creator_channel_versions
    ADD COLUMN IF NOT EXISTS persona_id uuid
    REFERENCES channel_personas(id) ON DELETE CASCADE;

ALTER TABLE channel_strategy_proposals
    ADD COLUMN IF NOT EXISTS persona_id uuid
    REFERENCES channel_personas(id) ON DELETE CASCADE;

-- One default persona per existing channel, then wire dependents.
INSERT INTO channel_personas (
    channel_id, name, persona, strategy, persona_version, strategy_version, is_active
)
SELECT c.id,
       'Default',
       c.persona,
       c.strategy,
       COALESCE(c.persona_version, 0),
       COALESCE(c.strategy_version, 0),
       true
  FROM creator_channels c
 WHERE NOT EXISTS (
       SELECT 1 FROM channel_personas p WHERE p.channel_id = c.id
   );

UPDATE creator_channels c
   SET active_persona_id = p.id
  FROM channel_personas p
 WHERE p.channel_id = c.id
   AND p.is_active
   AND c.active_persona_id IS NULL;

UPDATE creator_channel_versions v
   SET persona_id = p.id
  FROM channel_personas p
 WHERE p.channel_id = v.channel_id
   AND v.persona_id IS NULL;

UPDATE channel_strategy_proposals sp
   SET persona_id = p.id
  FROM channel_personas p
 WHERE p.channel_id = sp.channel_id
   AND sp.persona_id IS NULL;

ALTER TABLE creator_channel_versions
    DROP CONSTRAINT IF EXISTS creator_channel_versions_channel_id_kind_version_key;
ALTER TABLE creator_channel_versions
    ADD CONSTRAINT creator_channel_versions_channel_persona_kind_version_key
    UNIQUE (channel_id, persona_id, kind, version);

DROP INDEX IF EXISTS channel_strategy_one_draft_idx;
DROP INDEX IF EXISTS channel_strategy_one_approved_idx;
CREATE UNIQUE INDEX channel_strategy_one_draft_idx
    ON channel_strategy_proposals (channel_id, persona_id) WHERE status = 'draft';
CREATE UNIQUE INDEX channel_strategy_one_approved_idx
    ON channel_strategy_proposals (channel_id, persona_id) WHERE status = 'approved';

-- research_runs stamp from creator_channels (the active persona mirror).
CREATE OR REPLACE FUNCTION research_runs_stamp_intelligence() RETURNS trigger AS $$
BEGIN
    IF NEW.channel_id IS NOT NULL THEN
        SELECT c.persona_version, c.strategy_version, c.context_version
          INTO NEW.persona_version, NEW.strategy_version, NEW.context_version
          FROM creator_channels c
         WHERE c.id = NEW.channel_id;
        SELECT p.id INTO NEW.strategy_proposal_id
          FROM channel_strategy_proposals p
          JOIN creator_channels c ON c.id = p.channel_id
         WHERE p.channel_id = NEW.channel_id AND p.status = 'approved'
           AND p.persona_id IS NOT DISTINCT FROM c.active_persona_id
         ORDER BY p.approved_at DESC NULLS LAST
         LIMIT 1;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;