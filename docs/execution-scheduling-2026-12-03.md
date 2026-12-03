# Execution scheduling: classes, slots, priority, leases and deadlines (2026-12-03)

Agent A workstream. Code: `api/app/scheduler.py` (new), `research_worker.py`,
`remote_inference.py`, `worker_protocol.py` (claim, lease, completion),
`user_limits.py`, `ratelimit.py`, `config.py`, and the admission / park /
deadline paths of `intelligence.py`. Migration `0076_user_daily_usage.sql`.
Every number below was measured today; "SIMULATED" marks runs whose model
device was `scripts/qa_journeys.py`'s fake device on the isolated stack
`clipdesk-iso-a` (its own database in the test Postgres). It shows scheduling
behaviour, not model quality or real model timing.

**Takes effect only where this code runs.** The production VPS still runs the
older code and creates the owner's research jobs. The device-claim changes
(priority, short lease, one-trip claim and completion) apply as soon as the
API that the Mac worker talks to (`clipdesk-api-1`, localhost:8000) is
restarted, including for jobs that production creates. The research-slot,
parking and admission changes apply only to runs that this code executes.

## 1. Root causes (with evidence)

| Defect | Cause | Evidence |
|---|---|---|
| D1 one slot blocks everyone | `RESEARCH_CONCURRENCY` default 1 for topic runs, deepen, daily steps and channel audits together. A run whose model call no device took kept its slot for the whole wait (`remote_worker_wait_seconds` 600 s, and the deadline was extended while the call was queued). | QA report: 13+ min hold. Managed DB, last 7 days: interrupted runs up to 5,034 s. |
| D2 duplicate runs | `start_topic_run` ran `SELECT … FOR UPDATE`, which locks nothing when no row exists, then inserted the run and its job in two later transactions. | QA F1: 12 concurrent starts created 10 runs. |
| D7 limits exceeded | `enforce()` counted today's audit rows; the audit row is written at the end of the request. | QA F3: 50 concurrent requests accepted against a cap of 40. |
| D13 poll 429s | The poll budget (300 a minute) was keyed by client IP. | QA: 10 creators behind one IP, 60 % of polls refused. |
| D14 slow recovery | 300 s device lease; the stalled job also blocked the device's own next claim (`device_heavy_busy`). | QA F6: 318 s recovery. |
| ~6 s per call | See section 4. Mostly round trips to the managed database on the device's claim and completion, plus the run's 3 s poll interval. | `research_execution_events`, last 3 days: the gap from "Queued" to "model running" falls into 3.0-3.3 s, 6.0-6.5 s and 9.5-9.6 s buckets (45 calls, median 3.3 s). That is the production poller's 3 s interval plus the claim. |
| Lost answers after a park | The device's completion overwrites the job's `idempotency_key` (`{job}:{attempt}`). A run that parked while its call was being generated could not find the answer when it resumed, so it queued the same prompt again. | Managed DB: every done inference job in the last 3 days carries a `{uuid}:` key, none carries `infer:`. |
| Resumed run loses its mode | `resume_topic_run` queued the job with `mode = "daily"`, so a resumed quick or deep run ran on the daily budget. | Source. |

## 2. The policy

### Classes (`api/app/scheduler.py`)

| Class | What | Where it runs | Concurrency |
|---|---|---|---|
| LIGHTWEIGHT | The API-side part of a research run: retrieval, metadata, trend reads, deterministic gates, persistence. Daily-pipeline steps. | The research runner, pool `research` | `research_concurrency` = 4 (env `RESEARCH_CONCURRENCY`, bounded 1..8) |
| (background) | Channel audits | Pool `audit` | `audit_concurrency` = 1 (env `AUDIT_CONCURRENCY`, 1..4). An audit can no longer queue ahead of research. |
| LIGHT_INFERENCE | Small calls a person waits for in the page: `studio_hooks`, `studio_beat`, `claim_verify`, `interest_suggestions`, `onboarding_*`, `trending*`, … | The paired device | Claim priority 0 |
| HEAVY_INFERENCE | Research and script calls (ideation, plan, outline, narration, package, warm-up) | The paired device | Claim priority 1. **One heavy slot per device** (unchanged; see section 3). |
| MEDIA | Render and transcription | Media worker or an admin's device | Unchanged |

Each research pool's cap is exact. Claims run under a per-pool advisory lock and
count only live (heartbeating) jobs of that pool. Each runner thread reuses one
direct connection: a fresh TLS connect to the managed database measured
**2.34 s**, and every claim poll, finish, fail and park used to open one. A
connection that turns out dead is retried once on a new one. After it finishes
a job, a runner claims again at once instead of sleeping for a poll interval.

### Cooperative parking (D1)

While a topic run waits for a model call that no device has taken
(`ParkPolicy`, `complete_json(parkable=True)`, durable calls only), it checks
every 5 s with one autocommit read:

- **No computer online for the owner** (own or org-shared device seen within
  45 s): it parks after a 3 s grace. Status `waiting`. The device's
  reconnection wakes it, as before.
- **Computer online but busy, and another run is waiting for a research
  slot**: it parks after 15 s (`research_park_after_seconds`). Status stays
  `running` with stage `queued` and the detail "your computer is busy with
  other work". This keeps it out of the 15-minute "no computer" wait limit.
- Otherwise it keeps waiting in place, as before. Nobody needs the slot, and
  parking would only add a resume.

A park saves the counters and returns the research job to the queue with a
60 s fallback delay. That frees the slot at once. The run is woken
immediately (`scheduler.wake_run`, on the ordered background writer) when a
device **claims** or **completes** the call it parked on. On resume, the
first call with the same request is answered from that same job, done or
still running (`payload.request_key`, `set_resume_job`). It is not asked a
second time. Optional calls such as angles and critique never park early.

### Device claim priority (worker_protocol.claim_jobs)

`ORDER BY priority, owner-first, order_epoch (oldest run first), available_at`.
New producers stamp `payload.priority` from the kind. The claim also works out
the priority from `payload.kind`, so interactive calls that the older
production code creates (without the stamp) still go first. The most an
interactive call waits is the remainder of the one call already running on
the device. A running generation is never pre-empted.

### Leases, heartbeats and retries (D14)

- The device lease is **90 s** (was 300 s). Every sign of life renews it:
  live output every 1.5 s while generating, progress, and the client's 60 s
  renewer.
- A device claims only when it is idle. Its own running jobs that have shown
  no sign of life for **20 s** are therefore leftovers of a crashed process.
  They are released on that claim and taken straight back.
- Each release counts an attempt. After 3 attempts (`MAX_DEVICE_ATTEMPTS`) the
  job **fails** with "the device stopped responding during this job N times"
  instead of bouncing for ever.
- The heavy lease is never handed on while the old call still runs. A crashed
  client's socket is closed, and Ollama stops on close. A live client gets 409
  on its next post and aborts. The local `~/.clipdesk/heavy.lock` stops two
  processes on one Mac from running inference at once.

### Deadlines and time accounting

| Job | Admission | Queue expiry | Execution | Heartbeat | Cancel | Retries | Terminal state |
|---|---|---|---|---|---|---|---|
| Research run (topic) | **New:** a run never started (no checkpoint, job still queued) within `research_wait_limit_seconds` (900 s) becomes `interrupted` with "not started in time" | Waiting for an absent computer: `interrupted` after 900 s (unchanged) | The run budget (`run_budget_seconds` 600 / quick 90 / deep 1500), fixed at admission. Queued and parked time is credited back once, **capped at 900 s in total across parks** (it was 900 s per segment). | Every stage; the research lease is reaped after 600 s silent | Flag checked each stage and each poll; `_stop_now` | 4 with backoff | done / partially_completed / budget_exhausted / failed / interrupted / cancelled |
| Device model call | Refused within 15 s of its deadline (unchanged) | `deadline_epoch`, swept every minute (unchanged) | Device stops at `deadline_epoch` (unchanged) | 90 s lease (was 300 s) | 409 on the next post | 3 (now also counted for crashed attempts) | done / failed with the reason |

Runs now record three times that add up across parks:

- `active_seconds`: execution time, accumulated over segments.
- `queued_seconds` = `wall_seconds` − `active_seconds`. This is admission plus every park.
- `wall_seconds`.

They also record `admission_seconds`, `parked_seconds`, `parks` and `park_reason`.

Before this change, `queued_seconds` was measured from the last segment's start
and `active_seconds` covered only the last segment. A deliberate Resume
(one transaction under the run's row lock) clears the deadline, its credit and
the park bookkeeping, and **keeps the run's mode**.

### Atomic admission (D2) and limits (D7)

- `start_topic_run` takes `pg_advisory_xact_lock(hashtextextended('research-admission:channel:<id>'))`
  (or the topic when there is no channel). The active-run, same-day and
  one-run-per-channel checks, the run insert, the annotation and the job insert
  then happen in that one transaction.
- `user_limits.enforce` reserves a unit in `user_daily_usage` (migration 0076)
  under a per-(user, kind) advisory lock. The count is
  `GREATEST(ledger, audit rows)`, so actions taken by older code still count.
  `LimitRefundMiddleware` gives the unit back when the request fails (status
  ≥ 400). Without the table (migration not applied) it falls back to the old
  count.
- Poll budgets (D13) are per session cookie or bearer token (hashed; no
  database lookup), 300 a minute each, with a per-IP ceiling of
  `rate_limit_poll_ip` (1,500 a minute). Unauthenticated polls keep the per-IP
  300.

## 3. Ollama: one versus two requests, cold versus warm (real device)

Guard: `scripts/bench_models.py`'s `Guard`. It holds `~/.clipdesk/heavy.lock`
and stops when a real job appears; the queue was empty at the start. The
driver is the scratch script `sched_bench.py`. It used the stored production
`production_package_fill` prompts on `qwen2.5-coder:14b`, with a unique first
line on each prompt so it was evaluated cold unless stated. Settings were
read only, from `/api/ps` and the server log's `server config` line: nothing
was changed.

Settings in effect:

- `OLLAMA_NUM_PARALLEL=0` (auto). The runner reports `parallel=1`, `n_seq_max = 1`.
- `OLLAMA_MAX_LOADED_MODELS=0` (auto).
- `OLLAMA_MAX_QUEUE=512`.
- `OLLAMA_CONTEXT_LENGTH=65536`. The 14B runs with `n_ctx` 32,768.
- `OLLAMA_KEEP_ALIVE=5m`, `OLLAMA_FLASH_ATTENTION=false`.
- Ollama 0.40.19.
- Mac with 36 GB (38,654,705,664 bytes), 27.6 GiB available to Metal.

`ollama ps` before: `qwen2.5-coder:14b`, 15.2 GB, all in VRAM, context 32,768.

| Call | Load s | Prompt tokens | Prompt eval s | First token s | Completion tokens | tok/s | Wall s |
|---|---|---|---|---|---|---|---|
| cold model, cold prompt | 4.34 | 609 | 2.17 | 6.52 | 132 | 27.5 | 11.32 |
| warm model, cold prompt | 0 | 608 | 2.11 | 2.13 | 132 | 27.2 | 6.97 |
| warm model, cached prompt | 0 | 609 | 0.05 | 0.10 | 132 | 28.0 | 4.82 |
| serial A | 0 | 608 | 2.09 | 2.09 | 132 | 28.2 | 6.77 |
| serial B | 0 | 581 | 1.98 | 2.02 | 116 | 28.3 | 6.12 |
| concurrent A | 0 | 609 | 2.04 | 2.06 | 132 | 28.6 | 6.67 |
| concurrent B | 0 | 580 | 1.98 | **8.61** | 113 | 28.5 | 12.57 |

Serial total **12.89 s** for 248 tokens; concurrent total **12.62 s** for 245
tokens. Ollama ran the two requests one after the other. B's first token came
after A had finished, and the generation rate did not change. The earlier 27%
"gain" (model-benchmark doc) came from prompt caching, not concurrency. With
`parallel=1` there is **no throughput gain**, so the scheduler keeps **one
heavy slot per device** and never stacks requests in Ollama's queue.

Cold versus warm: a cold 14B load costs **4.34 s**. The 27B costs 7.7-10 s
(model-benchmark doc, section 2), and the two never stay loaded together on
this Mac. A cached prompt head saves a further ~2 s per 600 tokens.

**Recommended settings** (for the owner to decide; not changed):

1. Keep `OLLAMA_NUM_PARALLEL` at 1/auto. Two slots would split the KV cache
   and memory for no throughput gain on this machine.
2. Set `OLLAMA_MAX_LOADED_MODELS=1`. It changes nothing in practice: the
   27B and 14B never stay loaded together (they evicted each other on every
   run), and the setting makes that explicit.
3. Set `OLLAMA_CONTEXT_LENGTH` to 16384 or less. The longest stored prompt is
   ~1.9k tokens and the longest reply ~1.5k; 65,536 inflates the KV cache.
   The 14B's resident size dropped from 15.3 GB at 32k to 10.4 GB at 8k
   (model-benchmark doc, section 2). This is the only change that could let
   both models stay loaded and remove the 4-10 s swap per run. Measure before
   adopting.
4. `OLLAMA_KEEP_ALIVE` of 15m would avoid the 4.3 s reload after idle gaps
   longer than 5 minutes between runs.
5. `OLLAMA_MAX_QUEUE=512` is harmless. The worker sends one request at a
   time, so it never queues more than one.
6. **Not Ollama: unset `REMOTE_WORKER_POLL_SECONDS=3`** in the API containers'
   environment (it is set in `clipdesk-api-1`). It overrides the 1 s code
   default, so every model call's start and finish is noticed up to 3 s late.
   The events show this as the 3.3 / 6.4 / 9.5 s quantisation.

## 4. The per-call gap between "queued" and "model running"

Database round trips per device request, counted inside the isolated API
against Postgres. A round trip is a statement, an implicit BEGIN or a COMMIT.
The before code is commit 2b2f22c's `worker_protocol` and the after code is
the new one, on the same database and the same device token:

| Request | Before RTs | After RTs | Before s @0.296 | After s @0.296 |
|---|---|---|---|---|
| device auth (every request) | 4 | 1 | 1.18 | 0.30 |
| claim, job found (incl. auth) | 11 | 4 | 3.26 | 1.18 |
| claim, queue empty (incl. auth) | 12 | 5 | 3.55 | 1.48 |
| completion (incl. auth) | 8 | 2 | 2.37 | 0.59 |
| renew (incl. auth) | 7 | 2 | 2.07 | 0.59 |
| live-output post (incl. auth; counted from the code, the post is unchanged) | 5 | 2 | 1.48 | 0.59 |

0.296 s is the measured median of one autocommit statement from
`clipdesk-api-1` to the managed database. A pooled session (BEGIN, statement,
COMMIT) measured 0.887 s, and a new direct connection 2.34 s.

Per model call on the critical path (the 14B in production conditions):

| Component | Before | After |
|---|---|---|
| device notices the job (hot poll 0.5 s / idle 3 s) | 0.25-1.5 s | unchanged (B owns the client) |
| claim request | ~3.3 s | ~1.2 s |
| run notices "running" (poll 3 s in env) | avg 1.5 s | avg 0.5 s if the env override is removed |
| completion post | ~2.4 s | ~0.6 s |
| run notices "done" | avg 1.5 s | avg 0.5 s if the env override is removed |
| **overhead per call** | **~9 s** | **~3 s** (~5 s while the 3 s poll stays) |

The "before" column matches the 9-15 s "not in Ollama" per job and the 7-8 s
between jobs measured in the model-benchmark doc. A script makes 4-5 calls,
so roughly 25-30 s comes off the first complete script once
`clipdesk-api-1` is restarted with this code. This is a projection; it
needs one real end-to-end run to confirm.

## 5. Verification on the isolated stack (SIMULATED device)

`verify.py` in the agent's scratch folder drives `clipdesk-iso-a`. YouTube was
put in its persisted quota-blocked state in the isolated database, so no quota
or paid credit was spent. RSS and GDELT were real.

| Check | Result |
|---|---|
| 12 concurrent `POST /me/channels/{id}/research`, same interest | 12 × 200 in 70 ms; **1 distinct run id, 1 `research_runs` row, 1 research job** (QA before: 10 runs) |
| Limits: 5 requests with an invalid mode, then 50 concurrent | 5 × 422 and the ledger stays at 0 (refunded). **40 accepted, 10 × 429**, ledger 40, audit rows 40; the 51st request gets 429 (QA before: 50 of 50 accepted) |
| Interactive priority | 5 bulk `video_script_part` jobs from an older run, queued first, plus an unstamped `studio_hooks` (as the old producer writes it). Claim order: **hook, bulk0…bulk4**. With a stamped `studio_beat`: beat first. |
| D14: device stalls mid-job, then claims again | The immediate re-claim is refused (`device_heavy_busy`: no double booking). The job is released and re-claimed by the restarted device **20.5 s** after the stall, then done (attempts 2). Before: bounded by the 300 s lease (318 s in QA F6). |
| Pools and parking, new policy | 6 creators with no device and 1 with a device start at once. **At most 4 research jobs ran at once** (the cap), with ≥ 2 running for 27.5 s (overlapping retrieval). Each device-less run parked as `waiting / no_device` after 18.5-19 s of active time (retrieval plus what was then a 15 s grace; now 3 s), freeing its slot. The device owner's run waited 17.6 s for a slot (all 4 were doing retrieval) and finished **done in 39.5 s** (admission 17.2 s, active 21.4 s). |
| Same shape, old policy vs new, equal waits (`REMOTE_WORKER_WAIT_SECONDS=90`; 2 creators with no device, then 1 with a device) | **Old policy emulated** (`RESEARCH_CONCURRENCY=1`, parking off): the run of the creator with a device had **not started after 480 s** (the test's limit). The device-less runs kept the single slot: queued time is credited to the wait (`deadline += credit`, up to 900 s), and a run that parked was re-queued every 20 s ahead of newer work. This is the D1 mechanism behind the QA's 13+ minutes. **New policy:** the run of the creator with a device **started after 1.2 s** and was **done in 44.4 s** (admission 0.35 s, active 43.3 s). The two device-less runs parked as `waiting / no_device` at 29.5 s; ≥ 2 runs ran at once for 19.8 s. |

## 6. Contract changes others must know

- `research_runs.status` can now be `running` with stage `queued` **after**
  checkpoints, with `counters.park_reason = "device_busy"`, meaning "parked
  behind other work on the computer". `waiting` still means "no computer".
- New `counters` keys:
  - `active_seconds` (now cumulative), `queued_seconds` (= wall − active),
    `admission_seconds`, `parked_seconds`, `parks`, `park_reason`;
  - `deadline_base_epoch`; `parked_at` and `parked_job_id` (internal);
  - `queue_credit_seconds` is now the cumulative total.
- New timeline event on a park: `lease_released` ("Research slot released…").
- Device protocol:
  - `lease_seconds` is 90 in the claim and renew responses.
  - A stale attempt of a restarted device is released on its next claim.
  - `/complete` succeeds in one statement. Its replay, 409 and 404 answers
    are unchanged.
- Inference job payloads carry `priority` (0 interactive, 1 normal) and
  `request_key`. To make a new interactive kind jump the queue, add it to
  `scheduler.INTERACTIVE_KINDS`.
- `remote_inference.complete_json(..., parkable=True)` is passed by
  `ai.run_ai` for `durable` calls only.
- Migration **0076_user_daily_usage.sql** is additive. Apply it before
  restarting; without it, limits fall back to the old non-atomic count.

## 7. Remaining

- One real end-to-end run on the owner's Mac after `clipdesk-api-1` restarts,
  to confirm section 4. Watch `counters.first_idea_seconds`,
  `first_script_seconds`, `queued_seconds` and `parks`.
- The production VPS needs this code for D1, D2, D7 and the admission
  deadline to apply to the owner's runs.
- The device's idle poll interval (`--interval 3` in the LaunchAgent; hot
  0.5 s for 45 s) belongs to the client owner. A long-poll claim would remove
  the remaining 0.25-1.5 s.
- `trending` refreshes run in the request thread, not on a bounded
  lightweight pool. They are bounded by the per-user and per-provider daily
  caps, not by a concurrency pool.
- When a run is stopped for not starting in time, its timeline event still
  reads "waited too long for your computer".
