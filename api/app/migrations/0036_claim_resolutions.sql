-- Creator claim resolutions: a separate audit ledger. A resolution clears the
-- approval gate only; it never rewrites the original external validation result.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS claim_resolutions jsonb
  NOT NULL DEFAULT '[]'::jsonb;
