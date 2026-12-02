-- SocialCrawl: primary permitted social/web research provider.
-- Credits are reserved/reconciled against the remote balance; HN stays excluded.

CREATE TABLE IF NOT EXISTS socialcrawl_settings (
  id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  enabled BOOLEAN NOT NULL DEFAULT false,
  daily_budget INT NOT NULL DEFAULT 30,
  per_run_budget INT NOT NULL DEFAULT 12,
  connection_test_budget INT NOT NULL DEFAULT 0,
  live_test_budget INT NOT NULL DEFAULT 3,
  auto_recharge_allowed BOOLEAN NOT NULL DEFAULT false,
  disabled_platforms JSONB NOT NULL DEFAULT '["hackernews"]'::jsonb,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO socialcrawl_settings (id) VALUES (1)
  ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS socialcrawl_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  channel_id UUID REFERENCES creator_channels(id) ON DELETE SET NULL,
  research_run_id UUID,
  purpose TEXT NOT NULL,
  endpoint TEXT NOT NULL,
  query TEXT,
  platforms TEXT[] NOT NULL DEFAULT '{}',
  idempotency_key TEXT NOT NULL,
  remote_request_id TEXT,
  remote_run_id TEXT,
  status TEXT NOT NULL DEFAULT 'reserved',
  credits_reserved INT NOT NULL DEFAULT 0,
  credits_used INT NOT NULL DEFAULT 0,
  credits_remaining INT,
  http_status INT,
  error TEXT,
  response_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
  UNIQUE (idempotency_key)
);

CREATE INDEX IF NOT EXISTS socialcrawl_requests_created_idx
  ON socialcrawl_requests (created_at DESC);
CREATE INDEX IF NOT EXISTS socialcrawl_requests_channel_idx
  ON socialcrawl_requests (channel_id, created_at DESC)
  WHERE channel_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS socialcrawl_requests_run_idx
  ON socialcrawl_requests (research_run_id)
  WHERE research_run_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS socialcrawl_daily (
  day DATE NOT NULL,
  credits_used INT NOT NULL DEFAULT 0,
  requests INT NOT NULL DEFAULT 0,
  PRIMARY KEY (day)
);
