-- D7: per-user daily allowances reserved atomically (user_limits.enforce).
-- One row per user, UTC day and limit kind. A request reserves one unit under
-- a transaction-scoped advisory lock; the count is the larger of this ledger
-- and the audit-log rows (which older code still counts on its own), so the
-- cap holds under concurrency and across mixed code versions. A request that
-- then fails (4xx/5xx) is refunded. Additive only: no existing table, column,
-- constraint or index is touched.
CREATE TABLE IF NOT EXISTS user_daily_usage (
    user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day        date NOT NULL DEFAULT current_date,
    kind       text NOT NULL,
    units      integer NOT NULL DEFAULT 0 CHECK (units >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, day, kind)
);
