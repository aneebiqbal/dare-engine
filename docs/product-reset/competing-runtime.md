# The competing runtime on the shared database

Status: **alive at the time of writing** (2026-12-02, 09:45 UTC / 14:45 PKT).
Investigation was read-only (`SELECT` on the managed database, local file
names and timestamps, `git`). Nothing was stopped, killed or changed.

## 1. Summary

A second copy of the Clipdesk API is attached to the managed Neon database
that the developer `.env` on this Mac points at. It runs an older research
runner that polls the same `jobs` table once a second and takes
`research_topic` jobs before, or instead of, the current application. Runs it
takes finish in under a minute with "Saved 0 complete idea(s)", because its
model endpoint does not resolve from where it runs.

It is **not on this Mac**. Its exact host could not be determined from the
evidence available to a database client (Neon shows its own proxy address, not
the client's). The owner action in section 6 removes it without needing to
know where it is.

## 2. Identity

| Property | Value | Evidence |
| --- | --- | --- |
| Worker id | `research-0` | `jobs.locked_by` while a job was running (seen by the principal); the id is `f"research-{i}"` only in commits `c54dfa1..ac887dd^` |
| Code version | **`a4c9d7c`** (m2, committed 2026-12-01 05:46 PKT), or a working tree between it and `1282980` | see below |
| Claim statement | `… WHERE kind = $2 AND state = 'queued' AND available_at <= now() … RETURNING id, payload` | captured live from `pg_stat_activity`, twice in 75 s, `application_name` empty |
| Claims | `research_topic` only (single kind, `=`). It does not know `research_deepen`, capabilities, leases or `research.execution_mode` | `git show a4c9d7c:api/app/research_worker.py` (`KIND = "research_topic"`) |
| Reaps | `running` rows of kind `research_topic` whose heartbeat is older than 600 s; at boot, the same kind older than 15 min | same file, and `intelligence.recover_interrupted` at that commit |
| Inference config | `LLM_PROVIDER=openai`, model name `qwen2.5-coder:14b`, base URL whose host name does not resolve there | `ai_usage`: provider `openai`, model `qwen2.5-coder:14b`, error `LLM unreachable: [Errno -2] Name or service not known`, latency 22–25 ms |
| Operating system | Linux with glibc | `[Errno -2] Name or service not known` is glibc's `EAI_NONAME`; macOS reports `[Errno 8] nodename nor servname provided` |
| Database access | the same role and the *direct* (non-pooled) URL as this Mac | unnamed direct connections running its claim; same `usename` |
| Scheduler | daily at 05:00 UTC (`RESEARCH_HOUR=5`, `RESEARCH_TIMEZONE=UTC` defaults) | `research.run` audit rows at 2026-12-01 05:04:35 and 2026-12-02 05:01:48 UTC, each with the same unresolvable-host error |
| Media worker | none observed | every live media-worker claim carries `capability IS NULL` (the current local worker); eight `TEXT_INFERENCE` jobs have sat `queued` untouched since 2026-12-01 19:21 UTC, which a pre-capability media worker would have taken |

How the version was pinned:

- The single-kind claim (`kind = $2`, `RETURNING id, payload`) exists only in
  `c54dfa1..1282980^`. From `1282980` on the runner uses `kind = ANY($2)`.
- Its runs write the stages `demand`, `gap`, `qualify`, `gate`. Those first
  exist in `a4c9d7c`.
- The intersection is `a4c9d7c` — the only commit in that window.
- `a4c9d7c` was **never pushed** (`origin/main` is `969eb2f`, one commit
  earlier; no remote ref contains it). The competing copy was therefore made
  from this Mac's working tree or from an image built here, between
  2026-12-01 00:46 UTC and about 10:54 UTC — not from GitHub.

How to tell its runs from current ones: provider `openai` (current code in
`REMOTE_WORKER` mode writes `remote_worker`), `research.topic` audit rows whose
`providers` contain `hackernews`, no `research.execution_mode` row for the run,
and a run that goes `plan → save` in 30–250 s with zero ideas.

## 3. Activity

| When (UTC) | What |
| --- | --- |
| 2026-12-01 05:04 | first daily scheduler run with the unresolvable-host error |
| 2026-12-01 19:23 → 23:17 | 40+ `topic_candidates` calls, all failed the same way, interleaved with successful `remote_worker` calls from the current code for the same users — the two runtimes racing for the same jobs |
| 2026-12-02 05:01 | daily scheduler run, failed the same way |
| 2026-12-02 09:01 → 09:06 | took 8 of 9 `research_topic` jobs enqueued four seconds apart; the ninth went to the current runner and parked as `waiting` |
| 2026-12-02 09:17:13 → 09:17:52 | **last completed run**: job `2f8ae868…`, run `32767c4d…`, claimed within one second of enqueue, 0 ideas |
| 2026-12-02 ~09:42 | **last observed alive**: its claim statement sampled twice on direct connections |

Local container facts for comparison: `clipdesk-api-1` was created
2026-12-01 22:55 UTC, runs the current runner (`application_name =
api-research`, worker id `api-research-N`), `EXECUTION_MODE=REMOTE_WORKER`,
`LLM_PROVIDER=recorded`. It cannot produce a row with provider `openai`.

## 4. Where it probably is

Ruled out on this Mac (checked, not assumed):

- Docker: one Compose project, five containers, all current code. Contexts
  `default` and `desktop-linux` are the same engine; Colima is not running.
- Host processes: no `uvicorn`; the only Clipdesk process is the owner's
  `local/worker_client.py run`. The PM2 daemon is running but its saved
  `clipdesk-api` / `clipdesk-web` entries last logged on 2026-12-01 00:51 PKT
  and nothing listens on their ports. Listeners are Docker (3100, 8000),
  Ollama and a host Postgres.
- Virtual machines: the one `qemu-system-aarch64` process is the Android
  emulator.
- Desktop apps: `/Applications/Clipdesk.app` (installed 2026-11-30) and
  `Clipdesk Missions.app` are not running, were built before `a4c9d7c`, and the
  Tauri shell starts its API against its own bundled Postgres
  (`desktop/src-tauri/src/lib.rs` sets `DATABASE_URL` to that), not Neon.
  `~/Library/Application Support/com.clipdesk.missions` was last modified
  2026-11-30. There are no Clipdesk launch agents and no `~/Library/Logs` entry.
- A macOS process anywhere: excluded by the glibc error text.

What remains, in order of likelihood. None is proven.

1. **A Linux server or VPS started from a copy of this working tree** on
   2026-12-01, following `docs/deploy-web.md` (PM2, no Docker) or
   `docs/super-sprint-03-deployment.md` (Compose on an Oracle Cloud VPS), with
   the development `.env` copied along. That explains every observation: the
   unpushed commit, the Neon direct URL, the Ollama model name, and a model
   host (`host.docker.internal` or similar) that resolves on this Mac under
   Docker Desktop but not on a plain Linux host. PM2 `autorestart` or Compose
   `restart: unless-stopped` explains why it is still up.
2. **A remote development sandbox or cloud agent workspace** that was given a
   snapshot of the working tree and the `.env` and started the stack.
3. **A collaborator's Linux machine** running a copy of the tree with the
   shared `.env` (the repository has a second remote for a fork).

Two supporting but ambiguous facts: `login_attempts` holds 57 successful
sign-ins by four accounts from one public address between 2026-12-01 15:08 and
22:09 UTC (local sign-ins appear as loopback or `172.18.x`), and that address
is not this Mac's current public address. That fits a hosted copy with real
users or a test client, but a dynamic address or a tunnel would look the same.

`git remote -v` shows two GitHub HTTPS remotes without embedded credentials;
`.github/workflows/ci.yml` has no deploy step; `web/releases/manifest.json`
has an empty `web_portal_url`. No deployment host name is recorded anywhere in
the repository.

## 5. Is it controllable from here

No. It is not a local process, container or VM, and no host name or access
path for it exists in the repository. It can only be cut off at the database,
which the owner controls (section 6), or stopped on its host by whoever
started it.

## 6. What the owner must do

In this order. Step 1 alone ends the interference.

1. **Rotate the Neon database role password** (Neon console → the project →
   Roles → reset password), then put the new pooled and direct URLs into this
   Mac's `.env` and restart with `make up`. The competing copy holds the old
   password and loses access immediately, wherever it is. Do not paste the URL
   into chat, tickets or commit messages.
2. **Give each environment its own database.** Create a separate Neon branch
   or project for development, or leave `DATABASE_URL` and
   `DATABASE_URL_DIRECT` empty so development uses the local `db` container.
   Use `make up-cert` for certification runs (`RUN.md`).
3. **Find and stop the old copy** so it does not come back with a new `.env`:
   check any server you deployed to on 2026-12-01 (`pm2 list`, `docker ps`),
   any remote workspace or agent sandbox that had this repository, and ask the
   fork's owner. On the host: `pm2 delete clipdesk-api clipdesk-web && pm2 save`
   or `docker compose down`.
4. **Confirm it is gone.** Run this a few times a second for a minute; an
   empty result throughout means no old runner is polling:

   ```sql
   SELECT application_name, backend_start, left(query, 120)
     FROM pg_stat_activity
    WHERE datname = current_database()
      AND query LIKE '%FROM jobs%WHERE kind = $2 AND state = ''queued''%';
   ```

   And after the next 05:00 UTC, no new `research.run` audit row with an
   `ai_usage` error of `Name or service not known`.
5. Until step 1 is done, treat the database credentials as shared with a
   machine you do not control, and treat every `research_topic` (legacy kind)
   run on this database as unreliable.

## 7. What the application now does about it

Implemented in `api/app/research_worker.py` (single source of truth) and
proved in `tests/unit/test_runtime_isolation.py`, including a run of the old
statements against Postgres 16.

| Fence | Effect on the old copy |
| --- | --- |
| Versioned kinds `research_topic.v2`, `research_deepen.v2` | its claim (`kind = 'research_topic'`), its reaper and its boot sweep match zero current rows |
| `capability = 'API_RESEARCH'` on research jobs | media workers since `3c94ecb` (claim and boot reset both `capability IS NULL`) and paired devices cannot take them |
| `deployment_id` + `contract` in the payload, checked in the claim and the reaper, and again before execution | two current deployments on one database do not take each other's jobs |
| The current runner never claims legacy kinds | jobs the old copy's scheduler and users create stay its own; the current app neither runs nor fails them |

What the fences do **not** cover, because both copies share the tables:

- The old copy still writes `research_runs`, `audit_log`, `ai_usage` and, when
  its model works, ideas. Its daily 05:00 UTC run still happens.
- Anything that reaches the old copy's HTTP API (its own web UI, a stale
  bookmark, a client configured with its URL) still enqueues legacy-kind jobs
  that only it runs.
- A media worker older than `3c94ecb` would claim any unknown kind with no
  capability check. None is attached today; the capability stamp does not stop
  one that old. Rotating the password does.
- Legacy `research_topic` rows already in the queue are left alone. After the
  old copy is gone, any still `queued` can be re-run from the UI.
- `DEPLOYMENT_ID` defaults to `APP_ENV` plus a hash of the database host and
  name. Two current deployments with the same `APP_ENV` on the same database
  get the same default and must set distinct values.
