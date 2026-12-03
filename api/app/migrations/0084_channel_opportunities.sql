-- Today's Best Opportunities (api/app/opportunities.py, Agent E).
--
-- Additive only and safe next to older application code on the same
-- database: two new tables, no change to any existing table, column,
-- constraint or index. Older code never reads them.

-- One slate per generation: the shared evidence pack every card cites, the
-- one bounded model call that proposed the cards (its job id), and the
-- outcome, including why fewer than five cards were kept.
CREATE TABLE IF NOT EXISTS opportunity_slates (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id        uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    user_id           uuid NOT NULL,
    report_id         uuid,                       -- channel_daily_reports row, when the daily pipeline made it
    slate_date        date NOT NULL,
    state             text NOT NULL DEFAULT 'queued',   -- queued | generating | done | failed
    inference_job_id  uuid,
    playbook_version  text NOT NULL,
    pack              jsonb NOT NULL DEFAULT '{}',      -- {interests, evidence, avoid}
    stats             jsonb NOT NULL DEFAULT '{}',
    detail            text,
    reason_fewer      text,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz
);
CREATE INDEX IF NOT EXISTS opportunity_slates_channel_date
    ON opportunity_slates (channel_id, slate_date DESC, created_at DESC);

-- One card. `card` holds the creator-facing fields (working title, premise,
-- why now, why viewers care, original contribution, dated evidence,
-- difficulty, recording effort, thumbnail direction, next action) and the
-- deterministic assessment behind its rank.
CREATE TABLE IF NOT EXISTS channel_opportunities (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slate_id      uuid NOT NULL REFERENCES opportunity_slates(id) ON DELETE CASCADE,
    channel_id    uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    interest_id   uuid,
    topic_id      uuid,
    rank          integer NOT NULL,
    archetype     text,
    mix           text,
    card          jsonb NOT NULL,
    status        text NOT NULL DEFAULT 'open',   -- open | saved | dismissed | researching | reangling | replaced
    run_id        uuid,                           -- the child research run ("research this")
    angle_job_id  uuid,                           -- the "find a different angle" inference job
    replaced_by   uuid,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS channel_opportunities_slate ON channel_opportunities (slate_id, rank);
CREATE INDEX IF NOT EXISTS channel_opportunities_channel_status
    ON channel_opportunities (channel_id, status, updated_at DESC);
