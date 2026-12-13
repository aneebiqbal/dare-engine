-- Mission 018.6: complete the in-editor voice-over take flow.
--
-- A take can be the preferred one for its clip, starts at an offset inside the
-- clip, and has its own level. The render mixes the preferred takes (or all of
-- them when none is marked) and still ducks the source audio under them.
ALTER TABLE idea_voiceovers
    ADD COLUMN IF NOT EXISTS preferred  boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS offset_seconds double precision NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS volume    double precision NOT NULL DEFAULT 1;

ALTER TABLE idea_voiceovers
    ADD CONSTRAINT voiceover_volume_range CHECK (volume > 0 AND volume <= 2),
    ADD CONSTRAINT voiceover_offset_range CHECK (offset_seconds >= 0);
