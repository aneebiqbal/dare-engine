-- Keep the provider's failure reason so a fallback is diagnosable instead of
-- a silent zero-token row.
ALTER TABLE ai_usage ADD COLUMN IF NOT EXISTS error text;
