-- Launch list for the public landing page. Additive only: two new tables, no
-- change to any existing table, column, constraint or index.
--
-- `launch_signups` holds the address and the time it was given, and nothing
-- else: no IP address, no user agent, no referrer. `email_norm` (lower-cased,
-- trimmed) carries the uniqueness so one person is one row.
--
-- `launch_event_counts` is an aggregate: one counter per event name per day.
-- It has no visitor identifier of any kind.

CREATE TABLE IF NOT EXISTS launch_signups (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email      text NOT NULL,
    email_norm text NOT NULL UNIQUE,
    source     text NOT NULL DEFAULT 'landing',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS launch_signups_created_idx
    ON launch_signups (created_at DESC);

CREATE TABLE IF NOT EXISTS launch_event_counts (
    day   date NOT NULL,
    name  text NOT NULL,
    count bigint NOT NULL DEFAULT 0,
    PRIMARY KEY (day, name)
);
