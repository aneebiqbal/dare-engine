-- Version-bound approval: an approval references one exact script version and
-- content fingerprint. Editing the script clears the binding until re-approved.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS approved_version integer;
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS approval_fingerprint text;
