-- Creator-entered outcome reviews after publishing (api/app/production.py).
--
-- One jsonb array per idea; each entry is exactly what the creator typed
-- (views, CTR, notes, ...) plus who recorded it and when. Nothing here is
-- estimated. Channel intelligence reads it through GET /production/feedback.
ALTER TABLE video_ideas
    ADD COLUMN IF NOT EXISTS production_feedback jsonb NOT NULL DEFAULT '[]'::jsonb;
