# Sprint 2026-12-05: research gateway, execution repairs, six directions

Status: implemented and verified locally. **Not deployed. Not committed by
this session** (see "Repository state" below).
Every claim below was run on this machine on 2026-12-05.

## 1. What was found (Phase 0, read in code, not docs)

Three read-only audits mapped the mandate against the code:

- **Channel intelligence:** channel intelligence, onboarding, strategy and
  learning.
- **Execution:** orchestration, failure classes, scheduling and skills.
- **Frontend:** routes, the Today screen and run controls.

Defects confirmed in code and fixed in this sprint:

| # | Defect | Evidence | Fix |
| --- | --- | --- | --- |
| 1 | **Cross-tenant creative memory.** `POST /creative-memory/signal` and `GET /creative-memory` had no channel ownership check, and `retrieve()` fell back to every channel's signals. | `api/app/creative_memory.py` | 404 unless the caller owns the channel; channel-blind fallback removed. |
| 2 | **API research runner unfenced.** A reaped-but-alive thread could `finish`/`fail`/`park` a job another worker had re-claimed. | `research_worker.finish/fail/park` matched `WHERE id` only | Each claim sets a fresh `attempt_id`; every write is fenced to it (`lease lost` logged, nothing written). |
| 3 | **Poison jobs requeued forever.** Reaper, reconcile and boot recovery ignored `attempts`. | `REAP_SQL`, `reconcile.py` step 2, `recover_interrupted` | The claim refuses `attempts >= POISON_ATTEMPTS` (6), so every requeue path is covered. The reaper fails these with a `quarantined:` reason. |
| 4 | **No jitter; permanent errors retried 4×.** | `research_worker.fail` | Backoff is 5·2ⁿ s (cap 300) × U(0.75, 1.25). `KeyError`/`TypeError`/`AttributeError`/`NotImplementedError` fail at once. |
| 5 | **Background research starved clicks; one account could hold every slot.** The claim was FIFO. | `CLAIM_SQL ORDER BY available_at` | Ordered by `scheduler.priority_sql` (scheduler-started work is stamped background), then by the account's running count, then FIFO. |
| 6 | **A failing scheduled topic restarted every 5-minute tick all day.** | `intelligence.daily_topic_research` | At most 2 scheduled starts per topic and channel since the creator's local midnight. |
| 7 | **Old local workers were never refused.** | The claim only stored the version | `WORKER_MIN_CLIENT_VERSION` (default 3, today's client) gets HTTP 426 with an "update this worker" message. The client sends its version and backs off to 5 min on 426. |
| 8 | **Approving a strategy erased creator data.** `approve()` replaced `creator_channels.strategy` wholesale (cadence, approved positioning, other keys). | `channel_profile.approve` | `merge_approved_strategy`: stated values win; empty values never erase. |
| 9 | **Runs did not record which intelligence produced them.** | No version columns on `research_runs` | Migration 0094: a BEFORE INSERT trigger stamps persona, strategy and context versions plus the approved proposal on every insert path. |
| 10 | **Strategy never led into research** ("six directions" missing). | `research_opportunities` never became interests | `api/app/directions.py` + migration 0095 (below). |
| 11 | **Synthetic progress bar.** A stage index rendered as a percent: 100 % while still saving. | `channel-overview.tsx stagePct` | Replaced by plain "Stage N of M". |
| 12 | **Unit suite "hang" at ~75 %.** A leaked `ai._queue_credit` context var gave a 1-second test wait up to 900 s of queue credit. | Faulthandler dump: `remote_inference.complete_json` | `tests/unit/conftest.py` resets run contextvars for every test. |
| 13 | **No way to tell what production runs.** rsync deploys have no `.git`. | No version endpoint | `GET /healthz/version` (source digest) + `scripts/source_digest.py --compare <url>`. |

## 2. What was built

- **Research gateway** (`api/app/research_gateway.py`):
  - 15 typed operations, each with typed input, typed output, capability,
    timeout, quota, retry, cache and URL policy.
  - A free-first provider registry (`api/app/research_registry.py`) with
    categories LOCAL, KEYLESS, FREE_QUOTA, OPTIONAL_PAID and
    AUTHORIZATION_REQUIRED. Paid providers need both
    `RESEARCH_GATEWAY_ALLOW_PAID` and a per-request opt-in.
  - A skill may only fetch URLs that earlier results returned. Partial
    results are explicit.
  - A UI panel under Settings → Research gateway.
  - Decision record and evaluation of 10 open-source projects:
    `docs/research-gateway-decision-record.md`,
    `docs/research-gateway-oss-evaluation.md`.
- **Private SearXNG** (`api/app/searxng.py`, `deploy/searxng/`,
  `docker-compose.searxng.yml`):
  - Private addresses only; public instances are refused by construction.
  - A token-checking Caddy gateway; images pinned by digest.
  - An allowlist of API-backed engines; `!bang` and `:lang` syntax stripped.
  - Per-engine breakers; CAPTCHAs and blocks are respected for an hour.
  - Time windows applied on publication dates. Measured: SearXNG drops every
    approved engine when `time_range` is set.
  - A relevance gate. Measured: scholarly engines return bag-of-words
    matches.
- **Six research directions** (`api/app/directions.py`, migration 0095,
  `web/components/channel-directions.tsx`):
  - Built deterministically from the approved strategy: audience questions,
    then competitor gaps, then topics, then pillars. Each card has
    opportunity, fit, audience problem, signals (real basis), research
    questions, formats, feasibility, confidence and effort.
  - Stored as `channel_interests` (`source='strategy'`), so "Research this",
    batch and daily research work unchanged. Favourites included.
  - Synced on approval. Never padded and never deletes; old directions are
    marked stale.
- **Today screen:** the nav says "Today"; the page asks "What should you
  create today?", names the channel it recommends for, and skips ideas older
  than 21 days. "Library" (`/clips`) has its own nav entry.

## 3. Verification

| Check | Result |
| --- | --- |
| Gateway + SearXNG unit tests | 68 passed (`tests/unit/test_research_gateway.py`, `test_searxng.py`) |
| New repair tests | runner fencing 8, creative-memory isolation 4, strategy merge 3, daily cap 2, version gate 8, directions 6, build info 2 |
| Live SearXNG (pinned image, behind the gateway) | Token 200; no or wrong token, other path, POST: 401. 8 results in 3.4 s from 12 engines; cache, domain filter and bang stripping hold; `research_question` keyless 6.4 s with one page read |
| Fresh database | All migrations through 0095 apply from empty |
| Trigger 0094 on real Postgres | Channel run stamped persona 4 / strategy 7 / context 2 / proposal; channel-less run stays NULL |
| Directions sync on real Postgres | 6 of 6; idempotent; user interest keeps its source; strategy change keeps 6 stale, shows 2 of 6; favourite survives |
| Claim on real Postgres | Interactive before older background; fairness across accounts; poison never claimed and quarantined; stale `finish` refused |
| TypeScript | `npx tsc --noEmit` exit 0 |
| Full unit suite (local scratch DB, hermetic) | **1457 passed, 2 skipped, 4 failed** in 75 s; no hang. Failures: the 2 deployment-id tests that need the real `.env` (normally deselected, see BUILD_STATE), and 2 tests broken by the concurrent session's keyless-lane change (live GitHub/Stack Exchange calls in unit tests) |

## 4. Not done, and why (honest)

- **Production truth and deployment (Journey G): blocked.** Read-only SSH to
  the VPS was refused by this session's permission policy, and no deploy was
  attempted. `/healthz/version` makes the check one curl once deployed.
- **Unit suite and the shared database.** `.env` points at the shared managed
  database. Two suite runs from this session connected to it before this was
  noticed; they were stopped, and all later runs used a local scratch
  database. What those two runs did there was not determined. They were
  ordinary unit tests, but treat it as unverified.
- **Concurrent session.** Another session edited `intelligence.py` and
  committed part of this sprint's gateway work under its own commit
  messages (`d84a917`, pushed; `3754221`, local). Its fallback change makes
  three unit tests depend on the network:
  - `test_an_open_circuit_skips_the_provider_without_a_request`
  - `test_empty_sources_yield_no_invented_evidence`
  - `test_fallback_*`

  Those belong to that work, not to this sprint.
- **Not started (large mandate sections):**
  - the adaptive interview fed by audit evidence;
  - multi-persona per channel;
  - YouTube Analytics OAuth;
  - hardware-aware scheduling from telemetry;
  - batch evidence sharing across topics;
  - executable skill schemas;
  - the 20-run benchmark and live browser certification (Journeys A–J).

## 5. Repository state

All changes are in the working tree, uncommitted. Another session is
committing to `main` in the same working tree, so committing or branching
from here would mix or disturb its work. The owner decides how to land this
(see the handover message).
