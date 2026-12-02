-- Channel interests and one-click channel research (additive).
--
-- An interest is what a creator wants researched for one channel: a broad
-- subject or a specific question. Each maps to an existing `topics` row and is
-- researched through the existing durable topic pipeline; there is no second
-- research engine. Runs record which interest they served, the "research more"
-- feedback that steered them, and the source plan that was actually used.
CREATE TABLE IF NOT EXISTS channel_interests (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id         uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    label              text NOT NULL,
    question           text,
    research_questions jsonb NOT NULL DEFAULT '[]',
    priority           integer NOT NULL DEFAULT 0,
    status             text NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active', 'paused')),
    source             text NOT NULL DEFAULT 'user',
    topic_id           uuid REFERENCES topics(id) ON DELETE SET NULL,
    last_researched_at timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS channel_interests_channel_idx
    ON channel_interests (channel_id, status, priority, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS channel_interests_label_idx
    ON channel_interests (channel_id, lower(label));

-- No foreign key on interest_id: deleting an interest must keep run history.
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS interest_id uuid;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS feedback jsonb;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS source_plan jsonb;
CREATE INDEX IF NOT EXISTS research_runs_channel_created_idx
    ON research_runs (channel_id, created_at DESC);
