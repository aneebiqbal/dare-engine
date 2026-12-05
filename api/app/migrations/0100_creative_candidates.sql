-- Creative candidate provenance (mandate §2): every useful model reply is
-- stored the moment it arrives, with its stage and validation status, instead
-- of living only inside a run's in-memory list until the whole tournament
-- finishes. A downstream failure can no longer discard an upstream premise.
--
-- Also the per-call instrumentation columns the latency investigation needs:
-- attempts, prompt/completion characters, validation time and queue delay.
-- `latency_ms` alone could not distinguish a slow prompt from a slow
-- generation.

ALTER TABLE ai_usage
    ADD COLUMN IF NOT EXISTS attempts        integer NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS prompt_chars    integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS completion_chars integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS validation_ms   integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS queue_ms        integer;

CREATE TABLE IF NOT EXISTS creative_candidates (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    topic_id    uuid NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    run_id      uuid,
    stage       text NOT NULL CHECK (stage IN ('premise', 'concept', 'title')),
    parent_id   uuid,
    fingerprint text NOT NULL,
    title       text NOT NULL,
    premise     text,
    archetype   text,
    effort      text,
    angle       text,
    hook        text,
    source_ids  text[] NOT NULL DEFAULT '{}',
    raw         jsonb NOT NULL,
    validation  text NOT NULL DEFAULT 'unvalidated'
                CHECK (validation IN ('unvalidated', 'valid', 'rejected', 'failed_schema')),
    validation_reason text,
    rank        integer,
    selected    boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now()
);
-- One row per (stage, title, premise): a recovery round that re-proposes the
-- same premise updates the row instead of duplicating it, which is what the
-- upsert in persist_creative relies on.
CREATE UNIQUE INDEX IF NOT EXISTS creative_candidates_fingerprint_idx
    ON creative_candidates (fingerprint);
CREATE INDEX IF NOT EXISTS creative_candidates_topic_idx
    ON creative_candidates (topic_id, created_at DESC);
CREATE INDEX IF NOT EXISTS creative_candidates_run_idx
    ON creative_candidates (run_id);
