# Restoring a ClipDesk database backup

Backups are written by `make backup` (`scripts/backup.sh`, `pg_dump` →
`backups/clipdesk-<UTC timestamp>.sql.gz`, git-ignored, mode 600).

## Drill (verified 2026-12-03)

The backup `clipdesk-20261203T094439Z.sql.gz` (768 KB) was restored into an
empty scratch database in the isolated test Postgres. It took about 1 s.
Row counts matched the dump exactly:

| Table | Rows |
|---|---|
| users | 11 |
| creator_channels | 12 |
| video_ideas | 21 |
| research_runs | 43 |
| evidence_items | 602 |
| jobs | 181 |
| schema_migrations | 69 |

## Steps

1. Create an EMPTY target database. Never restore over a live one:
   `createdb restore_target`.
2. Restore:
   `gunzip -c backups/<file>.sql.gz | psql -d restore_target -v ON_ERROR_STOP=0`.
   - `pg_dump` 17 writes `SET transaction_timeout` and `\restrict` lines. On
     Postgres 16 the first gives one harmless "unrecognized configuration
     parameter" error.
   - Older `psql` does not understand `\restrict`. Filter it with
     `grep -vE '^\\(un)?restrict '`.
3. Verify the counts:
   - compare `SELECT count(*)` for the tables above against the dump's COPY
     sections;
   - check that `schema_migrations` lists every file in `api/app/migrations/`.
4. Point an API at the restored database only after the verification passes.
   On boot it applies any migration that is newer than the backup.

## Not covered yet

- **Object storage:** recordings, projects and clips are not in this backup.
- **Schedule, encryption, offsite copy:** none yet. Use the managed database's
  point-in-time recovery, and schedule `make backup` with an encrypted offsite
  copy.
