-- Six personalised research directions per channel (api/app/directions.py).
-- A direction IS a channel interest (source 'strategy'), so it flows into the
-- existing research, batch and daily paths without a second topic system.
-- ``direction`` holds the card (opportunity, fit, audience problem, signals,
-- research questions, formats, feasibility, confidence, effort) and the
-- strategy version it came from. ``favorite`` is the creator's own pin.
ALTER TABLE channel_interests ADD COLUMN IF NOT EXISTS direction jsonb;
ALTER TABLE channel_interests ADD COLUMN IF NOT EXISTS favorite boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS channel_interests_direction_idx
    ON channel_interests (channel_id) WHERE direction IS NOT NULL;
