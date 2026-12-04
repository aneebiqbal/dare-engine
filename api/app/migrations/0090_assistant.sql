-- Assistant chat and creative-memory signals (principal architect, 2026-12-04).
--
-- Additive only: two new tables, no change to any existing table. Code released
-- before this migration never reads them.

-- One thread per signed-in user. The assistant is contextual, so the thread
-- carries the last known page context; it is a hint for the prompt, never a
-- permission boundary (every action still re-checks ownership server-side).
CREATE TABLE IF NOT EXISTS assistant_threads (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title        text NOT NULL DEFAULT 'New conversation',
    context      jsonb NOT NULL DEFAULT '{}',
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS assistant_threads_user_updated
    ON assistant_threads (user_id, updated_at DESC);

-- Every message, including the parsed intent and the action taken, so the
-- owner can inspect what the assistant actually did rather than trust a claim.
CREATE TABLE IF NOT EXISTS assistant_messages (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id    uuid NOT NULL REFERENCES assistant_threads(id) ON DELETE CASCADE,
    role         text NOT NULL CHECK (role IN ('user', 'assistant')),
    body         text NOT NULL,
    intent       text,
    action       jsonb NOT NULL DEFAULT '{}',
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS assistant_messages_thread_created
    ON assistant_messages (thread_id, created_at);

-- Lightweight feedback signals captured anywhere in the app (idea cards,
-- script studio, assistant suggestions). Reversed explicitly by the owner;
-- absence of feedback is never recorded as a signal.
CREATE TABLE IF NOT EXISTS creative_signals (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind         text NOT NULL,          -- like | dislike | archive | steer
    code         text NOT NULL,          -- funnier | easier | too_generic | ...
    subject_type text NOT NULL DEFAULT 'idea',
    subject_id   text,
    topic_id     uuid,
    note         text,
    reversed_at  timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS creative_signals_user_kind
    ON creative_signals (user_id, kind, created_at DESC);
