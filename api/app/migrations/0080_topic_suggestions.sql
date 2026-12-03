-- Daily topic discovery (api/app/topic_discovery.py).
--
-- Additive only: two new tables, nothing existing is altered, so the older
-- production code on the same database is unaffected.
--
-- A scan is one bounded sweep of free, dated sources (release feeds, official
-- changelogs, GDELT, ...) for one channel on one local day. Its suggestions are
-- kept so a repeat request is answered from storage in well under a second
-- while a refresh runs in the background, and so a creator's Save / Dismiss /
-- Research choices survive the next scan (keyed by the suggestion's stable key).
CREATE TABLE IF NOT EXISTS topic_suggestion_scans (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id   uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    local_day    date NOT NULL,
    timezone     text NOT NULL DEFAULT 'UTC',
    status       text NOT NULL DEFAULT 'running',   -- running | ok | partial | failed
    started_at   timestamptz NOT NULL DEFAULT now(),
    finished_at  timestamptz,
    coverage     jsonb NOT NULL DEFAULT '[]',        -- per source: asked, items, outcome
    rejected     jsonb NOT NULL DEFAULT '[]',        -- vague candidates and why
    error        text
);
CREATE INDEX IF NOT EXISTS topic_suggestion_scans_channel_idx
    ON topic_suggestion_scans (channel_id, started_at DESC);

CREATE TABLE IF NOT EXISTS topic_suggestions (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id  uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    scan_id     uuid REFERENCES topic_suggestion_scans(id) ON DELETE SET NULL,
    key         text NOT NULL,                       -- stable per subject (e.g. repo + version)
    local_day   date NOT NULL,
    payload     jsonb NOT NULL,                      -- topic, why_today, sources, angles, ...
    state       text NOT NULL DEFAULT 'new',         -- new | saved | dismissed | researched
    interest_id uuid,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel_id, key)
);
CREATE INDEX IF NOT EXISTS topic_suggestions_channel_day_idx
    ON topic_suggestions (channel_id, local_day DESC);
