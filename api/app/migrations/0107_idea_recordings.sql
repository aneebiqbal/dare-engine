-- Mission 015: real capture and grounded understanding.
--
-- idea_recordings links an idea to the recordings captured or imported for it,
-- so retakes and history survive a refresh. studio_recordings gains the observed
-- transcript and the detected moments, so the product reasons about what
-- ACTUALLY happened in the footage rather than what the plan assumed.
--
-- Nothing here invents a result: the transcript is the spoken audio, the moments
-- are measured from the media, and a missing analysis is reported as missing.

ALTER TABLE studio_recordings ADD COLUMN IF NOT EXISTS transcript jsonb;
ALTER TABLE studio_recordings ADD COLUMN IF NOT EXISTS moments jsonb;

CREATE TABLE IF NOT EXISTS idea_recordings (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    idea_id      uuid NOT NULL REFERENCES video_ideas(id) ON DELETE CASCADE,
    recording_id uuid NOT NULL REFERENCES studio_recordings(id) ON DELETE CASCADE,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind         text NOT NULL DEFAULT 'capture',   -- capture | import
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idea_recordings_idea_idx ON idea_recordings (idea_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idea_recordings_recording_idx ON idea_recordings (recording_id);
