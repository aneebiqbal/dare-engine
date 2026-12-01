-- SSD library V2: preserve the original source identity and where it came from
-- so a recording can be deduplicated, re-associated and resumed safely.
ALTER TABLE studio_recordings ADD COLUMN IF NOT EXISTS source_fingerprint text;
ALTER TABLE studio_recordings ADD COLUMN IF NOT EXISTS source_path text;
ALTER TABLE studio_recordings ADD COLUMN IF NOT EXISTS drive text;
ALTER TABLE studio_recordings ADD COLUMN IF NOT EXISTS recorded_at timestamptz;
CREATE INDEX IF NOT EXISTS studio_recordings_fingerprint_idx
    ON studio_recordings (user_id, source_fingerprint);
