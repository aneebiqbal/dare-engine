-- Scene visual assets: the rights-aware material a scene needs.
--
-- One row per (scene, requirement). `rights_status` is the single field the UI
-- and the export read; it is never inferred from a URL, only set by research or
-- the creator. `availability` is separately recorded because a public-domain
-- asset can still be unreachable, and a reachable page is not evidence of
-- rights. Nothing here fabricates a link: `source_url` is empty until a real
-- one is supplied and verified.

CREATE TABLE IF NOT EXISTS scene_assets (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id      uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    scene_key    text NOT NULL,
    scene_label  text,
    kind         text NOT NULL CHECK (kind IN (
                     'reference_image', 'stock_footage', 'public_domain',
                     'creative_commons', 'official_docs', 'open_source_graphic',
                     'sound_effect', 'music', 'screen_recording',
                     'original_footage', 'thumbnail')),
    title        text NOT NULL,
    source_url   text,
    source_name  text,
    rights_status text NOT NULL DEFAULT 'rights_unknown' CHECK (rights_status IN (
                     'ready_to_use', 'attribution_required', 'reference_only',
                     'creator_must_record', 'creator_must_create',
                     'rights_unknown')),
    attribution  text,
    availability text NOT NULL DEFAULT 'unknown' CHECK (availability IN (
                     'available', 'unavailable', 'unknown')),
    preview_url  text,
    purpose      text,
    action       text,
    verified_at  timestamptz,
    created_by   uuid,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- The workspace reads one idea's assets grouped by scene, newest scene first.
CREATE INDEX IF NOT EXISTS scene_assets_idea_idx
    ON scene_assets (idea_id, scene_key, created_at DESC);
CREATE INDEX IF NOT EXISTS scene_assets_rights_idx
    ON scene_assets (idea_id, rights_status);
