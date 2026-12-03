-- Plans, per-organization entitlements and test-mode billing state
-- (additive, idempotent).
--
--   plans                 the catalogue: free / pro / team and their limits.
--   organization_plans    which plan an organization is on and the
--                         subscription lifecycle state. NO row means "no plan
--                         assigned": user_limits falls back to the deployment
--                         settings exactly as before this migration, so
--                         applying it changes no existing account's limits.
--   organization_usage    per-organization daily counters for metered units
--                         that are not already audited (paid-provider credits).
--   billing_events        every verified webhook delivery, unique per provider
--                         event id (replays are no-ops).
--
-- Limits are a JSON object. A key that is absent falls back to the deployment
-- setting (or no cap); JSON null means unlimited; an integer is the cap.
-- Prices are deliberately not stored: no payment provider is activated.

CREATE TABLE IF NOT EXISTS plans (
    code       text PRIMARY KEY,
    name       text NOT NULL,
    limits     jsonb NOT NULL DEFAULT '{}'::jsonb,
    active     boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- ON CONFLICT DO NOTHING: an operator who tuned a plan keeps the tuning.
INSERT INTO plans (code, name, limits) VALUES
  ('free', 'Free', '{"channels": 1, "research_requests_daily": 10,
     "script_writes_daily": 10, "studio_actions_daily": 20,
     "channel_audits_daily": 3, "devices": 1, "paid_credits_daily": 5,
     "members": 1}'::jsonb),
  ('pro', 'Pro', '{"channels": 5, "research_requests_daily": 40,
     "script_writes_daily": 30, "studio_actions_daily": 60,
     "channel_audits_daily": 12, "devices": 2, "paid_credits_daily": 30,
     "members": 1}'::jsonb),
  ('team', 'Team', '{"channels": 25, "research_requests_daily": 200,
     "script_writes_daily": 150, "studio_actions_daily": 300,
     "channel_audits_daily": 50, "devices": 10, "paid_credits_daily": 150,
     "members": 10}'::jsonb)
ON CONFLICT (code) DO NOTHING;

CREATE TABLE IF NOT EXISTS organization_plans (
    organization_id          uuid PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
    plan_code                text NOT NULL REFERENCES plans(code),
    status                   text NOT NULL DEFAULT 'active',
    -- Per-organization overrides merged over the plan's limits (same format).
    limits_override          jsonb NOT NULL DEFAULT '{}'::jsonb,
    provider                 text,
    provider_customer_id     text,
    provider_subscription_id text,
    trial_ends_at            timestamptz,
    current_period_end       timestamptz,
    canceled_at              timestamptz,
    test_mode                boolean NOT NULL DEFAULT true,
    created_at               timestamptz NOT NULL DEFAULT now(),
    updated_at               timestamptz NOT NULL DEFAULT now()
);
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'organization_plans_status_check'
    ) THEN
        ALTER TABLE organization_plans ADD CONSTRAINT organization_plans_status_check
            CHECK (status IN ('trialing', 'active', 'past_due', 'canceled'));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS organization_usage (
    organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    day             date NOT NULL DEFAULT current_date,
    kind            text NOT NULL,
    units           integer NOT NULL DEFAULT 0,
    PRIMARY KEY (organization_id, day, kind)
);

CREATE TABLE IF NOT EXISTS billing_events (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    provider        text NOT NULL,
    event_id        text NOT NULL,
    type            text NOT NULL,
    organization_id uuid REFERENCES organizations(id) ON DELETE SET NULL,
    payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
    outcome         text,
    received_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (provider, event_id)
);
