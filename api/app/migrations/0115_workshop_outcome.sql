-- Mission 024: converge every database that applied 0113 before its outcome
-- columns existed. Editing an applied migration is not enough: the migration
-- ledger records the filename, not its contents, so an early 0113 stays early.
-- These statements are idempotent and safe on a database that already has them.
ALTER TABLE workshop_versions ADD COLUMN IF NOT EXISTS outcome_contract jsonb;
ALTER TABLE workshop_versions ADD COLUMN IF NOT EXISTS certification jsonb;