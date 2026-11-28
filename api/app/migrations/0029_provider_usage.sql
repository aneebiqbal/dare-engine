-- Provider quota ledger. Deterministic bookkeeping for permitted requests;
-- the connectors never read or write this table themselves.
CREATE TABLE IF NOT EXISTS provider_usage (
    provider text NOT NULL,
    day      date NOT NULL DEFAULT current_date,
    requests integer NOT NULL DEFAULT 0,
    units    integer NOT NULL DEFAULT 0,
    PRIMARY KEY (provider, day)
);
