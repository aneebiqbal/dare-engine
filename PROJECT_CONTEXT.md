# Clipdesk — project context

Compact living index. Updated only after something was run and observed.
Detailed history: `BUILD_STATE.md` (verification log), `docs/cycle-*-report.md`,
`docs/context/*` (Sprint-1 deep dive, partly historical). When this file and a
report disagree, the newer run wins.

Last updated: 2026-12-04.

## What it is

A local-first creator operating system. A creator connects their Mac, describes
an objective, and Clipdesk coordinates research, creative invention,
scriptwriting, production and learning. Inference runs on the owner's Apple
Silicon through a paired local worker (Ollama / MLX); the cloud API orchestrates
and stores everything in PostgreSQL. There is no unrestricted remote shell and
no always-on cloud inference.

## Architecture

| Piece | Where | Notes |
| --- | --- | --- |
| API | `api/app/*.py` (FastAPI, Python 3.14) | 342 routes; every route calls `current_user`/`require_admin` first |
| Web | `web/` (Next.js App Router, TypeScript, Tailwind) | 61 routes; dark graphite + burnt coral |
| Worker | `worker/worker_app/*`, `worker/clip/*` | claims media/vision jobs, renders Shorts |
| Local client | `local/worker_client.py` | pairing, heartbeat, telemetry, keep-awake |
| Desktop | `desktop/` (Tauri) | bundles Python/Node/Postgres/FFmpeg; unsigned |
| Database | PostgreSQL | 82 migrations; managed Neon in prod, local in tests |
| Queue | `jobs` table | atomic claims, leases, heartbeats, bounded retries |
| Shared | `shared/llm.py`, `shared/key_crypto.py` | one OpenAI-compatible client, copied into both images |

## Verified functionality (2026-12-04)

- Unit suite: **1335 passed, 2 skipped, 0 failed** (`pytest tests/unit -q`, exit 0).
  Hermetic guards in `tests/unit/conftest.py` fail fast on a test that would open
  a real research-worker connection or read shared provider/plan state.
- TypeScript clean (`cd web && npx tsc --noEmit`); production build exit 0.
- Fresh database: all 82 migrations apply.
- Live API on `127.0.0.1:8000`: `/healthz` ok, `/healthz/ready` ready,
  `/dashboard` and `/me/execution` return 401 unauthenticated (not 404).
- Research → ideas → scripts → production book/PDF pipeline verified end to end
  on the local 27B model (see `BUILD_STATE.md`).
- Skill hierarchy: 33 registered skills, each with a real code target; a target
  that does not resolve is reported `MISSING`, never hidden.
- Execution Center: SSE stream of parent runs + child model calls, with replay.
- Hardware telemetry: device-sampled CPU/GPU/memory/swap/temperature, stored in
  `worker_telemetry`, system vs Clipdesk-separated, unavailable stays `None`.
- Independent watchdog (`scripts/watchdog.py`, PM2 `clipdesk-watchdog`, make
  target `watchdog`): a 2026-12-05 dry run and apply against the shared DB both
  reported 0 actionable conditions (0 orphaned children, 0 stale leases, 0
  duplicate pending inference, 0 expired queued jobs, 0 stale warm-ups, 0
  expired workflows). `unconsumed_results` (~650) is historical completed
  output whose runs already ended, not an active fault. `api/app/db.close()`
  keeps standalone shutdown quiet.
- Adaptive model router (`api/app/model_router.py`,
  `shared/model_registry.json`): skills declare a capability, not a model; the
  router picks a verified model by profile, free memory and residency, with an
  explicit fallback chain and `plan_batch` to group compatible work.
  `docs/model-registry-2026-12-05.md` records the verified licences, sizes and
  the M3 Max hardware limits. Semantic dedupe/rerank lives in
  `api/app/semantic.py` (embeddings when present, deterministic token overlap
  otherwise).
- Competitor outlier analysis (`api/app/outliers.py`): format-segmented
  (Shorts vs long-form), age-gated, median + MAD robust z, minimum sample size,
  explicit uncertainty. Exposed additively as
  `channel_context.analyze_uploads()["performance_by_format"]`; it never
  produces CTR, retention or revenue.

## Outstanding defects / limits

- **Execution recovery (P0, fixed 2026-12-04, commit `b7bdb08`).** Measured on
  the production DB: `channel_daily.v2` jobs reached `attempts=44` because every
  park counted as an attempt; `run_once` reset the run deadline on each park, so
  a 10-minute budget could overrun by parking; Execution Center displayed
  `remaining = deadline + queue credit` (a 10-minute run could show 21 minutes);
  and 6 queued inference jobs were orphaned under terminal parents. Fixes:
  `park()` returns the claim's attempt, the park deadline reset is removed, the
  displayed remaining is clamped to the budget, and `api/app/reconcile.py`
  (`GET|POST /admin/reconcile`, dry-run by default) cancels orphaned queued
  children and requeues stale leases. Only job state changes; research, scripts
  and evidence are never deleted.
- **Reconciliation completed 2026-12-05.** `api/app/reconcile.py` now also
  expires live workflows past their deadline (truthful `budget_exhausted`),
  cancels duplicate pending inference (one idempotency key, one job), cancels
  stale model warm-ups, abandons queued inference only past the 24 h admission
  ceiling (a renewable call is no longer killed at its generation deadline),
  and counts unconsumed completed results. `scripts/watchdog.py` runs the same
  safe repairs outside the API process (PM2 `clipdesk-watchdog`, dry run by
  default). Research job keys are stable execution identities
  (`research:{run_id}`, `deepen:{run_id}`, `research:{run_id}:resume:{gen}`);
  `research_worker.enqueue` is idempotent on the unique key.
- **Retry amplification is capped, not eliminated.** Research retries are
  `MAX_RETRIES = 4` with backoff; parks are now uncounted. The 2026-12-05
  inventory still shows 37 historical jobs with `attempts > 8` (max 44); those
  are old rows, not new behaviour.
- **Zero-evidence research (fixed 2026-12-05, commit `d84a917`).** A run returned
  "every source failed or returned nothing" because StackExchange/GitHub issues
  were only planned for software topics and the remaining lanes (GDELT, one
  Guardian RSS feed) are unreachable from this network; the dead lanes then ate
  the whole 25 s sweep so YouTube/Tavily/Exa never started. The keyless lanes
  are now planned for every topic, a relevance-filtered keyless fallback runs if
  a sweep still returns zero, and audience lanes are held for publisher feeds
  only for an 8 s grace. Live: 0 → 18 records for "Video editing".
- **First-idea latency misses the 90 s target.** Measured ~3.4 min to the first
  qualified idea and ~8.5 min to a complete script on the 27B model.
  Needs a faster creative model or a smaller pool.
- **2 concurrent inference requests measured 1.01×** on a contended runtime — do
  not raise concurrency.
- **Unsigned macOS .dmg**; Windows blocked (no runner); Urdu ASR not measured.
- **No Google OAuth credentials**, so YouTube channel OAuth is unproven.
- **Billing is test-mode only**; no payment provider, no live refunds.
- **Relay control API** has no native auth (loopback-only; accepted risk).
- `docs/context/*` describes the older gameplay "Missions" product and is kept
  for history, not as current truth.

- **Concurrent work (uncommitted, preserved).** The working tree carries a
  research-fallback change (`api/app/intelligence.py`,
  `tests/unit/test_evidence_fallback.py`): keyless StackExchange / GitHub-issues
  lanes when every planned lane fails, so a dead feed cannot produce a
  zero-evidence run. It is not part of commit `a329f6d` and was left untouched.

## Product decisions

- Local inference is the default; cloud providers are optional and budgeted.
- No fabricated analytics: CTR/retention/revenue/overlap stay `null` unless a
  provider actually returns them.
- No fabricated ideas to satisfy a count; insufficient concepts are reported as
  exploratory directions.
- Research jobs are versioned and deployment-stamped so multiple API replicas or
  an old deploy cannot claim or reap each other's work.
- Queue waiting is credited back to a run's generation budget; parked time is
  not generation time.
- Monetary refunds stay disabled until explicit policy and limits are approved.

## Active skills

33 registered (`skills/registry.json`), families: mission/creator intelligence,
research planning and retrieval, evidence verification, trend/topic/opportunity
discovery, creative invention, humor/twist/curiosity/originality, criticism,
storytelling, scriptwriting, scene direction, fact-checking, production planning,
editing, short-form, publishing, preference learning, skill evaluation, claim
validation. Exposed at `GET /skills/registry` and in Pipeline Center.

## Pipeline contracts

- Research job kinds: `research_topic.v2`, `research_deepen.v2`,
  `channel_audit.v2`, `channel_daily.v2`; capability `API_RESEARCH`; payload
  carries `deployment_id` + `contract` (`research_worker.py`).
- Two bounded pools: research (default 4 slots) and audit (default 1). A run
  whose model call no device picks up parks and frees its slot; `MAX_PARKS = 24`.
- Failure classes: transient network, provider unavailable, quota, auth, worker
  offline, model failure, invalid output, validation, deadline, permanent config.
  Transient retries are bounded (`MAX_RETRIES = 4`, backoff 5·2^n capped 300 s);
  permanent failures are not retried.
- Every mission reaches a truthful terminal state; a timed-out request does not
  release its physical execution slot while computation is still running.

## Performance measurements

| Metric | Measured | Target |
| --- | --- | --- |
| First qualified idea | ~3.4 min (27B) | 90 s (missed) |
| First complete script | ~8.5 min end to end | 300 s (missed) |
| 2 concurrent inference | 1.01× throughput | — (do not raise) |
| Unit suite | ~2-7 min, no network | hermetic |

## Production

- Web: `https://clipdesk.bpulse.dev` (Caddy TLS, PM2 `clipdesk-web` :3100).
- API: PM2 `clipdesk-api` :8000 on `deploy@162.35.45.37`, directory
  `/home/deploy/apps/dare-engine`, key `~/.ssh/relay_vps`.
- **Database: the VPS's own PostgreSQL 16** (`postgresql://clipdesk@127.0.0.1:5432/clipdesk`,
  98 tables, 84 migrations). Moved off Neon on 2026-12-05 because the Neon
  `free_v3` project exceeded its quota and refused every connection. The Neon
  data is **not** in the VPS database (it could not be exported while over
  quota) — the VPS DB starts empty.
- **Local dev reaches the same VPS DB** through an SSH tunnel
  (`ssh -N -L 15432:127.0.0.1:5432 deploy@162.35.45.37`); `.env` points at
  `127.0.0.1:15432` and the Docker stack at `host.docker.internal:15432`.
  **Namespace rule (2026-12-06):** a local stack must never resolve a
  `production-…` `DEPLOYMENT_ID`. `.env` no longer carries one; each stack sets
  its own (`scripts/dev_stack.sh` → `dev-<port>-<db>`), and both API startup
  (`settings.assert_namespace_safe()`) and job ownership
  (`research_worker.owns`) refuse a production id under a non-production
  `APP_ENV`. Local and VPS are separate queues unless an explicit, deliberate
  shared id is configured.
- Team accounts on the VPS DB: aneeb@bpulse.dev (admin), hassan@bpulse.dev
  (admin), najiullah@, madiha@, dawood@bpulse.dev (creators).
- Deploy: `VPS_SSH_KEY=~/.ssh/relay_vps scripts/deploy-pm2.sh` (backs up, rsyncs
  the cloud paths, rebuilds web, reloads PM2, health-checks, auto-rolls back).
  Last verified deploy: `5b3e878` (md5 of `api/app/invention.py` matched).
- Team channels (2026-12-04): Breakthrough Pulse (`@breakthroughpulse`, aneeb),
  Najiullah (najiullah), Aneeb Iqbal (aneeb). Each carries its strategy brief as
  persona/strategy versions and 8 research topics.

## Acceptance criteria / how to verify

```sh
.venv/bin/python -m pytest tests/unit -q          # green, no non-loopback sockets
cd web && npx tsc --noEmit                        # clean
cd web && npm run build                           # exit 0
make check                                        # mock-leak + licence gates
make accept                                       # API acceptance, throwaway DB
```

A change is done when: its own tests pass, the full unit suite is green, and the
result was observed on this machine (no fabricated numbers).
