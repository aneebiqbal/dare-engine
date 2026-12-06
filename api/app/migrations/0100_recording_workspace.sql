-- Recording workspace + editing assembly (round 4, agent I).
--
--   recording_scene_state  one row per (script, scene number): todo / recorded /
--                          skipped, the creator's note, which take is chosen and
--                          the exact scene content (fingerprint + script version)
--                          the status was set against. A later script version
--                          that changes the scene shows the old status as stale
--                          instead of silently carrying it over.
--   recording_takes        every take attached to a scene. A take points at an
--                          owned studio_recordings row (the existing upload
--                          storage), never at an arbitrary path.
--   edit_assemblies        one editing-pipeline run over the takes of a script
--                          version: stage, the decisions it made and the storage
--                          keys of the preview, export and captions it rendered.
--
-- Additive only: new tables, no change to existing rows. Code released before
-- this migration never reads these tables.
CREATE TABLE IF NOT EXISTS recording_scene_state (
    idea_id            uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    scene_n            integer NOT NULL,
    status             text NOT NULL DEFAULT 'todo',
    note               text,
    selected_take_id   uuid,
    script_version     integer,
    scene_fingerprint  text,
    updated_by         uuid REFERENCES users(id) ON DELETE SET NULL,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (idea_id, scene_n)
);

CREATE TABLE IF NOT EXISTS recording_takes (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id            uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    scene_n            integer NOT NULL,
    recording_id       uuid REFERENCES studio_recordings(id) ON DELETE SET NULL,
    user_id            uuid REFERENCES users(id) ON DELETE SET NULL,
    note               text,
    script_version     integer,
    scene_fingerprint  text,
    created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS recording_takes_idea_scene
    ON recording_takes (idea_id, scene_n, created_at);

CREATE TABLE IF NOT EXISTS edit_assemblies (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id            uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    user_id            uuid REFERENCES users(id) ON DELETE SET NULL,
    script_version     integer,
    script_fingerprint text,
    state              text NOT NULL DEFAULT 'queued',
    stage              text,
    plan               jsonb NOT NULL DEFAULT '{}'::jsonb,
    result             jsonb,
    error              text,
    preview_key        text,
    export_key         text,
    captions_key       text,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS edit_assemblies_idea
    ON edit_assemblies (idea_id, created_at DESC);
