-- Optional model editorial review: anchored per-dimension ratings with
-- rationale and evidence ids. Advisory metadata, never a score override.
ALTER TABLE video_ideas ADD COLUMN IF NOT EXISTS editorial_review jsonb;
