-- Bounded feedback counter for optional strategy re-evaluation drafts
-- (api/app/strategy_reeval.py). Does not touch approved strategy rows.

ALTER TABLE creator_channels
    ADD COLUMN IF NOT EXISTS strategy_feedback_state jsonb NOT NULL DEFAULT '{}';