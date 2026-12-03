-- Per-user shares of the daily provider caps (web_research.reserve_pair).
-- One row per provider, user and day; user_id '*' holds a global total that
-- has no provider_usage row of its own (trending's YouTube allowance).
-- Reserved atomically together with the global row; see web_research.py.
CREATE TABLE IF NOT EXISTS provider_user_usage (
    provider text NOT NULL,
    user_id  text NOT NULL,
    day      date NOT NULL DEFAULT current_date,
    requests integer NOT NULL DEFAULT 0,
    units    integer NOT NULL DEFAULT 0,
    PRIMARY KEY (provider, user_id, day)
);
