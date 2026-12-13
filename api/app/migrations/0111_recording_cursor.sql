-- Recording-scoped pointer telemetry (Mission 018.6).
--
-- The telemetry is a sidecar of a recording, never an arbitrary file path: the
-- editing plan references `cursor.recording_id`, and only the recording owner
-- can read or replace the sidecar. Samples are normalised to the recorded frame
-- (0..1) with a recording-relative timestamp in seconds.
CREATE TABLE IF NOT EXISTS recording_cursor (
    recording_id uuid PRIMARY KEY REFERENCES studio_recordings(id) ON DELETE CASCADE,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source_width  integer NOT NULL DEFAULT 0,
    source_height integer NOT NULL DEFAULT 0,
    samples      jsonb NOT NULL DEFAULT '[]',
    clicks       jsonb NOT NULL DEFAULT '[]',
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS recording_cursor_user_idx ON recording_cursor(user_id);
