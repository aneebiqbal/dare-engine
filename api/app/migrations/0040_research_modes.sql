-- Explicit research modes share one pipeline with different budgets.
ALTER TABLE research_runs ADD COLUMN IF NOT EXISTS mode text NOT NULL DEFAULT 'daily';
