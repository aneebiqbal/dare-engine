-- Progressive research delivery: a qualified concept is saved before its
-- script exists, and the same row is updated when the script lands or fails.
--
--   script_state       none | generating | ready | failed. NULL on rows saved
--                      before this migration; readers then derive the state
--                      from the script body and the source run, as before.
--   script_error       the real reason a script could not be written.
--   script_updated_at  when the state last changed.
--
-- Additive only. No existing row is rewritten.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS script_state text;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS script_error text;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS script_updated_at timestamptz;
CREATE INDEX IF NOT EXISTS video_ideas_run_script_state_idx
    ON video_ideas (run_id, script_state);
