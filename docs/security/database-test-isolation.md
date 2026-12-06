# Database exposure from unit tests: incident record (2026-12-05)

Status: **investigated; production impact open.**
Confirmed findings are kept separate from inferences.

## Confirmed

1. **How tests reached the shared database.**
   - `.env` sets `DATABASE_URL` to the managed database that production also
     uses (RUN.md, "Current state of this machine").
   - `pytest tests/unit` loads it through pydantic-settings when run from the
     repository root.
   - Nothing stopped this: there was no separate test URL and no identity
     check.
2. **Runs that connected to it.**
   - Two runs started by the previous sprint session (stopped at about 20 %
     of collection order).
   - One run started by the concurrent session (PID 36540). It **completed**:
     "3 failed, 1415 passed, 2 skipped in 2537.45s (0:42:17)", output in
     `/tmp/unit_final3.txt`. It no longer exists (verified 03:44).
3. **Which unit tests can write to a real database.** Every statement that
   reached a real psycopg connection during a full run was traced (a
   temporary pytest plugin; 1463 tests; 52 statements; local scratch
   database). Five tests issue writes:

   | Test | Statement | Position in run |
   | --- | --- | --- |
   | `test_agent_control::test_one_inference_call_is_bounded_by_the_run_deadline` | `INSERT INTO ai_usage` | 1 % |
   | `test_agent_control::test_orphan_sweep_interrupts_only_waiting_runs_with_no_live_job` | `INSERT INTO research_execution_events` | 1 % |
   | `test_entitlements::test_daily_actions_are_capped_by_the_plan`, `::test_unverified_accounts_are_refused_when_verification_is_required` | `user_limits.RESERVE_SQL` → `INSERT … user_daily_usage` | 27 % |
   | `test_live_and_cancel::test_regenerate_returns_immediately_and_writes_in_the_background`, `::test_per_user_daily_limits_refuse_creators_but_not_admins` | same | 41 % |

4. **What those writes do on a fully migrated schema.** The five tests were
   replayed against a throwaway database migrated through 0095.
   `pg_stat_user_tables` afterwards:
   - `ai_usage` and `research_execution_events`: 0 tuples inserted. The
     statements fail on their non-UUID test ids before any row is written.
   - `user_daily_usage`: 3 tuples inserted, 0 live. They were aborted by the
     foreign key `user_daily_usage.user_id → users(id)`; the test user is the
     synthetic `aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa`.
   - No other table received rows. `plans`, `pipeline_lane` and
     `socialcrawl_settings` hold migration seed rows only.
5. **The managed database now refuses connections**, checked 03:5x with one
   direct read-only attempt: `ERROR: Your account or project has exceeded the
   quota. Upgrade your plan to increase limits.`
6. **Production is failing.** `https://clipdesk.bpulse.dev/api/health` → 502;
   `/api/healthz` and `/api/healthz/ready` → 500. The same `/api/health`
   returned 200 earlier on 2026-12-05.

## Inferred (not confirmed)

- **Data integrity.** On the shared database the `user_daily_usage` inserts
  persist only if a user with the synthetic id exists there. No other traced
  write can persist on any schema. **Most likely no test rows were written.**
  The confirming query could not be run because the database refuses
  connections (finding 5):

  ```sql
  SELECT EXISTS (SELECT 1 FROM users WHERE id = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa');
  ```
- **Quota.** A 42-minute suite run holding pooled connections keeps managed
  compute active and plausibly contributed to the quota being exhausted.
  Other load on the same database (production, another deployment) may also
  have. The provider's usage dashboard is the evidence that would decide it.
- **Unit tests that use the network.** `test_worker_protocol::test_legacy_pairing_cannot_redeem_a_self_service_device`
  failed only in the remote run; it passes locally with zero real SQL. It is
  probably latency-sensitive, not a data change.

## Not done (needs the owner)

- Restore database service: the plan or quota with the database provider.
- Run the confirming query above once connections are accepted.
- No remote rows were deleted or modified by this investigation (read-only
  attempts only).

## Prevention

Implemented in the same sprint; see "Fail-closed test database" below once
landed.
