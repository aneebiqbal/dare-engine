-- Channel profile questionnaire and reviewable strategy proposals
-- (see api/app/channel_profile.py).
--
-- Additive only, and safe next to older application code on the same
-- database: two new tables, no change to any existing column, constraint or
-- index. Older code never reads them; the approved strategy is ALSO written to
-- creator_channels.strategy (a normal 'strategy' version) with the keys older
-- code already reads, so every runtime sees the same approved direction.

-- The short adaptive questionnaire, one row per channel. `answers` is
-- {question_id: [option ids or the creator's own words]}; `followups` holds
-- the one optional model call (its job id, state and the questions it gave).
CREATE TABLE IF NOT EXISTS channel_profile_answers (
    channel_id    uuid PRIMARY KEY REFERENCES creator_channels(id) ON DELETE CASCADE,
    answers       jsonb NOT NULL DEFAULT '{}',
    skipped       jsonb NOT NULL DEFAULT '[]',
    followups     jsonb NOT NULL DEFAULT '{}',
    revision      integer NOT NULL DEFAULT 0,
    completed_at  timestamptz,
    updated_by    uuid,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);

-- Every strategy the intelligence job (channel_audit.v2) or the creator
-- proposes. Exactly one may be approved and at most one may be an open draft
-- per channel; a new proposal never replaces an approved one, it sits beside
-- it as the draft with `diff` against it. `inputs` holds fingerprints of what
-- the proposal was built from, so the next refresh sends only what changed.
CREATE TABLE IF NOT EXISTS channel_strategy_proposals (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel_id    uuid NOT NULL REFERENCES creator_channels(id) ON DELETE CASCADE,
    version       integer NOT NULL,
    status        text NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft', 'approved', 'superseded', 'discarded')),
    source        text NOT NULL DEFAULT 'intelligence'
                  CHECK (source IN ('intelligence', 'creator_edit')),
    strategy      jsonb NOT NULL DEFAULT '{}',
    diff          jsonb NOT NULL DEFAULT '{}',
    base_version  integer,
    inputs        jsonb NOT NULL DEFAULT '{}',
    audit_id      text,
    job_id        uuid,
    created_by    uuid,
    approved_by   uuid,
    approved_at   timestamptz,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (channel_id, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS channel_strategy_one_draft_idx
    ON channel_strategy_proposals (channel_id) WHERE status = 'draft';
CREATE UNIQUE INDEX IF NOT EXISTS channel_strategy_one_approved_idx
    ON channel_strategy_proposals (channel_id) WHERE status = 'approved';
CREATE INDEX IF NOT EXISTS channel_strategy_recent_idx
    ON channel_strategy_proposals (channel_id, version DESC);
