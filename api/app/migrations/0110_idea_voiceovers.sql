-- Per-clip voice-over studio (Mission 017).
--
-- A voice-over belongs to one idea and one editing-plan item, so the render can
-- place it at that item's timeline offset. `source` records how it was made:
-- 'mic' (recorded in the browser), 'import' (an externally recorded file) or
-- 'tts' (synthetic, always labelled). The original audio is kept; mixing is
-- non-destructive and happens at render time.
CREATE TABLE IF NOT EXISTS idea_voiceovers (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id     uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_index  integer NOT NULL,
    text        text NOT NULL DEFAULT '',
    source      text NOT NULL DEFAULT 'mic'
                CHECK (source IN ('mic', 'import', 'tts')),
    audio_key   text,
    duration    double precision,
    state       text NOT NULL DEFAULT 'ready',
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idea_voiceovers_idea_idx
    ON idea_voiceovers (idea_id, item_index);
