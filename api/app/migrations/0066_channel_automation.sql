-- Opt-in, per-channel trend-radar settings. One row per channel; absence
-- means "never configured" (trend_radar.get_settings reports the honest
-- disabled default rather than failing).

CREATE TABLE IF NOT EXISTS channel_automation (
    channel_id            uuid PRIMARY KEY REFERENCES creator_channels(id) ON DELETE CASCADE,
    enabled               boolean NOT NULL DEFAULT false,
    interval_minutes      integer NOT NULL DEFAULT 60,
    max_new_opportunities integer NOT NULL DEFAULT 1,
    last_checked_at       timestamptz,
    last_signal_count     integer NOT NULL DEFAULT 0,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now()
);
