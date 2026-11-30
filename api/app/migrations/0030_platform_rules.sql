-- Platform intelligence: versioned, evidence-backed rules.
--
-- A rule identity is stable; its content lives in immutable versions. Editing a
-- rule creates a new draft version and publishing supersedes the previous one.
-- Evaluations record exactly which version was applied, so historical
-- recommendations stay reproducible.
CREATE TABLE IF NOT EXISTS platform_rules (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug             text NOT NULL UNIQUE,
    platform         text NOT NULL,
    format           text NOT NULL,
    category         text NOT NULL,
    status           text NOT NULL DEFAULT 'draft',
    current_version  integer NOT NULL DEFAULT 0,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS platform_rule_versions (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id             uuid NOT NULL REFERENCES platform_rules(id) ON DELETE CASCADE,
    version             integer NOT NULL,
    statement           text NOT NULL,
    evidence_level      text NOT NULL,
    source_urls         text[] NOT NULL DEFAULT '{}',
    verified_at         date,
    review_due_at       date,
    applicability       jsonb NOT NULL DEFAULT '{}',
    default_weight      numeric(5,2) NOT NULL DEFAULT 1.0,
    configurable_weight numeric(5,2) NOT NULL DEFAULT 1.0,
    enforcement_type    text NOT NULL DEFAULT 'EDITORIAL_GUIDELINE',
    limitations         text,
    status              text NOT NULL DEFAULT 'draft',
    change_note         text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    published_at        timestamptz,
    UNIQUE (rule_id, version)
);
CREATE INDEX IF NOT EXISTS rule_versions_rule_idx ON platform_rule_versions (rule_id, version);
CREATE INDEX IF NOT EXISTS rule_versions_status_idx ON platform_rule_versions (status, review_due_at);

CREATE TABLE IF NOT EXISTS platform_rule_evaluations (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id       uuid NOT NULL REFERENCES platform_rules(id) ON DELETE CASCADE,
    rule_version  integer NOT NULL,
    subject_type  text,
    subject_id    text,
    decision      text NOT NULL DEFAULT 'applied',
    detail        text,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS rule_eval_subject_idx
    ON platform_rule_evaluations (subject_type, subject_id);
