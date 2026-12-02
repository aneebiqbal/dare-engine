-- Columns that exist on the long-lived development database but were never
-- written as a migration, so a database built from migrations alone lacked
-- them and the dashboard query failed. Additive and a no-op where they exist.
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS niche text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS audience text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS language text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS avatar_color text;
ALTER TABLE creator_channels ADD COLUMN IF NOT EXISTS onboarding_done boolean NOT NULL DEFAULT false;
