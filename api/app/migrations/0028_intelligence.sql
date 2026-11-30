-- General-purpose creator intelligence.
--
-- Topics replace the assumption that every idea belongs to a game. Evidence is
-- stored with full provenance (provider, method, retrieval time, authorization
-- context, allowed usage, retention) and a fingerprint so a record is never
-- ingested twice. Research runs gain topic ownership, real counters and a
-- structured result instead of a human-readable line only.
CREATE TABLE IF NOT EXISTS topics (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug       text NOT NULL UNIQUE,
    name       text NOT NULL,
    categories text[] NOT NULL DEFAULT '{}',
    keywords   text[] NOT NULL DEFAULT '{}',
    region     text,
    language   text,
    enabled    boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS evidence_items (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_id             uuid NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    provider             text NOT NULL,
    method               text NOT NULL,
    source_url           text NOT NULL,
    external_id          text,
    title                text NOT NULL,
    summary              text,
    published_at         timestamptz,
    retrieved_at         timestamptz NOT NULL DEFAULT now(),
    authorization_context text,
    allowed_usage        text NOT NULL DEFAULT 'PERMITTED_EDITORIAL_PROCESSING',
    retention_until      timestamptz,
    fingerprint          text NOT NULL UNIQUE,
    created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS evidence_topic_idx ON evidence_items (topic_id, retrieved_at DESC);
CREATE INDEX IF NOT EXISTS evidence_provider_idx ON evidence_items (provider, fingerprint);

ALTER TABLE research_runs ALTER COLUMN game_id DROP NOT NULL;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS topic_id uuid REFERENCES topics(id) ON DELETE SET NULL;
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS counters jsonb NOT NULL DEFAULT '{}';
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS result jsonb;
CREATE INDEX IF NOT EXISTS research_runs_topic_idx ON research_runs (topic_id, created_at);
