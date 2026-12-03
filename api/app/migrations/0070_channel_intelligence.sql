-- Channel intelligence: accumulating channel memory and the daily pipeline
-- (see api/app/channel_context.py and api/app/daily_pipeline.py).
--
-- Additive only. The durable channel audit keeps its checkpoint in
-- creator_channels.context_audit (0069) and runs as research-queue kind
-- `channel_audit.v2`; it needs no table of its own.

-- What the channel has learned, one row per source record, with provenance and
-- the date it was observed. Rows are upserted by (channel, kind, source_id), so
-- re-reading the same run, idea or feedback never duplicates it.
CREATE TABLE IF NOT EXISTS channel_memory (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id   uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    kind         text NOT NULL
                 CHECK (kind IN ('finding', 'rejected_idea', 'feedback', 'outcome')),
    subject      text NOT NULL,
    detail       jsonb NOT NULL DEFAULT '{}',
    provenance   text NOT NULL,
    source_type  text NOT NULL,
    source_id    text NOT NULL,
    observed_at  timestamptz NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel_id, kind, source_id)
);
CREATE INDEX IF NOT EXISTS channel_memory_recent_idx
    ON channel_memory (channel_id, kind, observed_at DESC);

-- Opt-in daily intelligence schedule, one row per channel. Absence means
-- "never configured" (disabled).
CREATE TABLE IF NOT EXISTS channel_daily_settings (
    channel_id        uuid PRIMARY KEY REFERENCES creator_channels(id) ON DELETE CASCADE,
    enabled           boolean NOT NULL DEFAULT false,
    run_hour          smallint NOT NULL DEFAULT 7 CHECK (run_hour BETWEEN 0 AND 23),
    timezone          text NOT NULL DEFAULT 'UTC',
    quiet_start       smallint CHECK (quiet_start BETWEEN 0 AND 23),
    quiet_end         smallint CHECK (quiet_end BETWEEN 0 AND 23),
    max_interests     smallint NOT NULL DEFAULT 3 CHECK (max_interests BETWEEN 1 AND 5),
    max_ideas         smallint NOT NULL DEFAULT 5 CHECK (max_ideas BETWEEN 3 AND 5),
    deadline_minutes  smallint NOT NULL DEFAULT 15 CHECK (deadline_minutes BETWEEN 5 AND 60),
    daily_run_budget  smallint NOT NULL DEFAULT 4 CHECK (daily_run_budget BETWEEN 0 AND 12),
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);

-- One row per pipeline execution: its checkpoint (resumable), the topic runs
-- it started and the final report the channel workspace shows.
CREATE TABLE IF NOT EXISTS channel_daily_reports (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id        uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    user_id           uuid NOT NULL,
    report_date       date NOT NULL,
    trigger           text NOT NULL CHECK (trigger IN ('scheduled', 'manual')),
    state             text NOT NULL DEFAULT 'queued'
                      CHECK (state IN ('queued', 'running', 'waiting', 'done', 'partial',
                                       'failed', 'cancelled')),
    stage             text,
    detail            text,
    job_id            uuid,
    cancel_requested  boolean NOT NULL DEFAULT false,
    checkpoint        jsonb NOT NULL DEFAULT '{}',
    report            jsonb NOT NULL DEFAULT '{}',
    error             text,
    deadline_at       timestamptz NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    started_at        timestamptz,
    finished_at       timestamptz,
    updated_at        timestamptz NOT NULL DEFAULT now()
);
-- At most one scheduled pipeline per channel per local day, across replicas.
CREATE UNIQUE INDEX IF NOT EXISTS channel_daily_reports_scheduled_idx
    ON channel_daily_reports (channel_id, report_date) WHERE trigger = 'scheduled';
CREATE INDEX IF NOT EXISTS channel_daily_reports_recent_idx
    ON channel_daily_reports (channel_id, created_at DESC);
