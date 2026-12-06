-- Creator persona, competitor intelligence and the per-channel Creative
-- Playbook (api/app/persona.py, api/app/competitor_intel.py, playbook.py).
--
-- Additive only: four new tables, no change to any existing column,
-- constraint or index, so older application code on the same database keeps
-- working (it never reads them).

-- The persona interview: what the creator answered to the contextual
-- follow-ups, which questions were asked (so they are not repeated and their
-- wording varies), and the state of the one optional model inference call.
CREATE TABLE IF NOT EXISTS channel_persona_state (
    channel_id    uuid PRIMARY KEY REFERENCES creator_channels(id) ON DELETE CASCADE,
    answers       jsonb NOT NULL DEFAULT '{}',
    asked         jsonb NOT NULL DEFAULT '[]',
    inference     jsonb NOT NULL DEFAULT '{}',
    updated_by    uuid,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);

-- Every persona version, append-only. `fields` is {field key: {value, status
-- (confirmed|inferred|approved|edited|rejected), confidence, evidence[],
-- source, ...}}. The current persona is the highest version; reverting
-- writes a new version copied from an older one, so nothing is lost.
CREATE TABLE IF NOT EXISTS channel_persona_versions (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id    uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    version       integer NOT NULL,
    fields        jsonb NOT NULL DEFAULT '{}',
    change        jsonb NOT NULL DEFAULT '{}',
    created_by    uuid,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel_id, version)
);
CREATE INDEX IF NOT EXISTS channel_persona_versions_recent_idx
    ON channel_persona_versions (channel_id, version DESC);

-- Reference creators found by competitor intelligence, with their editorial
-- profile. Only public metadata (titles, durations, publish dates, public
-- view counts, official thumbnail URLs); never CTR, retention, revenue or
-- audience overlap. One row per (channel, reference YouTube channel).
CREATE TABLE IF NOT EXISTS competitor_profiles (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id     uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    external_id    text NOT NULL,
    platform       text NOT NULL DEFAULT 'youtube',
    display_name   text,
    source_url     text,
    niche          text,
    discovered_by  jsonb NOT NULL DEFAULT '{}',
    videos         jsonb NOT NULL DEFAULT '[]',
    profile        jsonb NOT NULL DEFAULT '{}',
    origin         text NOT NULL DEFAULT 'youtube_api'
                   CHECK (origin IN ('youtube_api', 'fixture', 'creator_added')),
    status         text NOT NULL DEFAULT 'active'
                   CHECK (status IN ('active', 'dismissed')),
    fetched_at     timestamptz,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel_id, platform, external_id)
);

-- The original per-channel Creative Playbook (signature formats, mechanisms,
-- storytelling, presentation), versioned like the persona.
CREATE TABLE IF NOT EXISTS channel_playbooks (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id      uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    version         integer NOT NULL,
    playbook        jsonb NOT NULL DEFAULT '{}',
    persona_version integer,
    created_by      uuid,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel_id, version)
);
