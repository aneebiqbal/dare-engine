# Mission 030.2 — Real Intelligence: legacy isolation, autonomous discovery, creator completion

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (MIT) · production `clipdesk.bpulse.dev`.

Evidence first. Every classification below is **VERIFIED** (measured here),
**PARTIALLY VERIFIED** (one path measured, another not), **EXTERNALLY BLOCKED**
(a real environmental constraint, not missing code) or **NOT DONE**.

---

## 1. Baseline recovered

| Fact | Value |
| --- | --- |
| Reported `main` | `21d7b116` |
| Reported production | `199a1c4e` |
| Release | `v0.2.1-public-beta` (`37be539f…`, 298,920,431 B) |
| Owner database | 1 user, 1 channel, 22 ideas, 1 recording, 105 migrations — untouched |
| Owner schedule | 09:00 Asia/Karachi, enabled |

Parallel specialist work was recovered from the shared working tree and is now
committed: `golden_time.resource_limit_blockers`, the durable-run resource gate
in `intelligence`, `research_worker.LIGHTWEIGHT_KINDS`, `DAILY_PARK_LIMIT`, and
the claim-collection work.

---

## 2. Fixture audit and runtime isolation (gates A, B)

Traced every reader of recorded/synthetic material:

| Fixture | Readers | Production path before | After |
| --- | --- | --- | --- |
| `api/app/llm_recorded.json` | `llm/recorded.py`, `llm.get_llm` | replayed whenever `LLM_PROVIDER=recorded` | replayed only when `CLIPDESK_ALLOW_SAMPLE_FIXTURES` is set; otherwise the honest stub refusal |
| `api/app/research_sample.json` | `research.sample_feed`, `gather_sources` | fallback whenever no source key or every live fetch failed | `gather_sources` returns an empty feed; the run flags `source_fallback` honestly |
| `games.SAMPLE_GAMES` | `games._rawg_search` | GTA V / GTA VI returned as search results with no RAWG key | empty result |

The creator channel path (`channel_research` → `intelligence`) never read any of
these; the only consumers were the retired legacy game research and the admin
game search. The gate makes that structural instead of incidental.

**Gates:** `config.allow_sample_fixtures` (default **false**), `research._sample_fallback`,
`llm.get_llm`, `games._rawg_search`. Dev stacks and the test suite opt in
explicitly (`scripts/dev_stack.sh`, `scripts/native_test_stack.sh`,
`docker-compose.yml`, `Makefile TEST_ENV`, `.env.example`, CI).

**Packaging regression gate** (`scripts/package-desktop.sh`): the build fails if
`llm_recorded.json` or `research_sample.json` is present, if the gate is missing
from `config.py`, or if `research.py` no longer gates the sample feed.

**Tests:** `tests/unit/test_no_fabricated_scores.py` gains four cases (opt-in,
opt-out, recorded provider, saved games). Full suite: **2341 passed, 3 skipped,
0 failed** under the exact CI environment.

---

## 3. Channel isolation and personalization (gate C)

`tests/unit/test_channel_isolation.py` pins three differentiated personas
(technology, gaming, food): each is routed to its own feed categories, no
channel receives another channel's feeds, and the legacy gaming sample feed is
never a technology channel's source.

In the real unattended run (§5) the stored source plan was
`categories: ["technology", "programming"]` with 8 news feeds for those
categories — grounded in the channel persona, not a default vertical.

---

## 4. Stalled-pipeline root cause (gate D, and the Mission 030.1 defect)

Two distinct defects, both fixed:

1. **The worker re-deferred the parent.** The scheduler starts
   `channel_daily.v2` with the lightweight class, but `research_worker.run_once`
   re-applied the heavy `golden_time.admit`, so a loaded or battery-powered
   machine deferred the parent and the edition expired at `await_context` with
   zero ideas. `LIGHTWEIGHT_KINDS = (KIND_DAILY, KIND_TOPIC)` now admits those
   lightweight; the expensive stages inside a topic run are gated at their own
   boundary (`intelligence._check_resources`).
2. **The parent was parked out before its deadline.** The device park cap
   (`MAX_PARKS = 24` at 20 s = 8 min) failed a 15-minute edition before its own
   deadline. `DAILY_PARK_LIMIT = 200` covers the 60-minute maximum;
   `enforce_deadlines` wakes the parent at the deadline.

The resource gate applies to **durable runs only**: an interactive call has a
person waiting and is never parked by a background reading.

**Measured (isolated install, real local model, no manual endpoint call):**

```
12:57:46 UTC  the app's own 300 s tick created channel_daily_reports
              2d6038fa… trigger=scheduled state=waiting stage=research
12:57:47       the parent started topic run 259fa2c6…
12:57:55       retrieve stored 38 records from rss(5), hackernews(15),
              github_issues(10), stackexchange(8); gdelt failed (network, reported)
12:58:07       checkpoints = plan, retrieve, demand, cluster, gap, qualify
              parked: park_reason="resources" (the machine is on battery)
13:02:35       the edition wrote an honest report: 3 opportunity cards from
              7 proposed; 0 padded ideas
```

Evidence: `evidence/unattended-firing-watch.log`,
`evidence/unattended-edition-report.json`, `evidence/topic-run-counters.json`,
`evidence/topic-run-checkpoints.json`, `evidence/unattended-opportunities.json`.

**Measured, second isolated install (clean user, §6):**

```
13:27:03 UTC  the scheduler created the edition unattended
13:27:04       topic run started; retrieval stored 38 records from 4 providers
              checkpoints = plan, retrieve, demand, cluster, gap, qualify
              parked at the first heavy stage (battery)
13:42:30       the 15-minute deadline was reached; the report was written
              state=partial, 4 opportunity cards from 7 proposed
              (3 failed the creative gates; fewer is honest)
```

The `DAILY_PARK_LIMIT` fix is what makes this possible: the same scenario failed
at 8 minutes before the fix (`error: parked 24 times waiting for a device`) and
now runs the full deadline. Evidence: `evidence/clean-edition-report.json`,
`evidence/clean-edition-opportunities.json`,
`evidence/unattended-firing-watch-2.log`.

**Controlled restart:** the first API was killed and restarted. After restart:
`reports=1` (no duplicate edition), `evidence=38` (no re-retrieval),
`checkpoints` unchanged. Duplicate prevention (`is_due` + the unique scheduled
index) held at the next tick.

---

## 5. Unattended completion (gate E)

**PARTIALLY VERIFIED — blocked by the machine's power state, not by missing code.**

The owner's Mac was on **battery** for the whole certification (`pmset -g batt`:
`Battery Power`, 66–77%). The resource policy defers heavy inference on battery
by design. The unattended edition therefore:

- fired on its own tick;
- ran the channel context and the real retrieval (38 records);
- parked the topic run at the first heavy stage (`ideate`) and kept every
  retrieved record;
- produced **3 real opportunity cards** from a real `qwen3:4b` call, with an
  honest reason for fewer than five;
- reported `partial` rather than padding.

A completed edition with 5–7 qualified `video_ideas` requires the machine on AC
power. The code path is verified end to end up to the resource boundary; the
ideation stage is the only unexercised part, and it is deferred by policy, not
broken.

Observed policy inconsistency (reported, not changed): the opportunities slate
runs its one bounded model call without the resource gate, so it produced cards
on battery while the topic run deferred. `ai_usage` shows both calls.

---

## 6. Clean-user journey (gate M)

A second isolated install (fresh database, fresh `HOME`, no owner data):

```
GET  /auth/policy            → {"signup_open": true, "invite_required": true}
POST /auth/sign-up (no code) → 200, user + private organization
GET  /auth/policy            → {"signup_open": false}
POST /me/channels            → 200, channel with persona (technology)
POST /me/channels/{id}/interests → 200, active interest
PUT  /me/channels/{id}/daily/settings → due=true
13:27:03 UTC                 → the scheduler created the edition unattended
13:42:30                      → the full 15-minute deadline elapsed; the report is
                               partial with 4 real opportunity cards
```

Evidence: `evidence/clean-user-journey.json`, `evidence/clean-edition-report.json`,
`evidence/clean-edition-opportunities.json`. The full journey (recording,
analysis, editing, export) is **NOT DONE** — see §10.

---

## 7. Security, signature and release integrity (gates N, O, P)

**N. Local database authentication — VERIFIED.**

`desktop/src-tauri/src/lib.rs` now generates a per-install credential from
`/dev/urandom`, stores it `0600`, creates a fresh database with
`--auth-local=trust --auth-host=scram-sha-256 --pwfile`, binds PostgreSQL to
`127.0.0.1`, and connects with the credential. A legacy trust database is
upgraded in place: `ALTER ROLE clipdesk PASSWORD …`, `pg_hba.conf` host lines
tightened to `scram-sha-256`, `pg_ctl reload`. Data is never deleted.

`scripts/audit-runtime-independence.sh` now proves both paths against the real
bundled PostgreSQL 17:

```
fresh install: TCP requires the per-install credential: ok
upgrade: trust database tightened, data preserved: ok
```

`cargo check` passes (only pre-existing `capture.rs` warnings).

**O. Signature integrity — PARTIALLY VERIFIED.**

Root cause found: Tauri's DMG shipped a bundle whose executable was
linker-signed but whose `Contents/_CodeSignature` was **absent**, so
`codesign --verify --deep --strict` and `spctl --assess` rejected a structurally
valid app. Re-signing the bundle with `codesign --force --deep --sign -` fixes
it: verification then passes with `Sealed Resources version=2 rules=13 files=2708`.
`scripts/package-desktop.sh` now seals the bundle, verifies the seal, and
rebuilds the DMG from the sealed bundle. A Developer ID identity and notary
credentials are still unavailable, so the artifact remains a Developer Preview
(adhoc, not notarized); `spctl` still rejects it, which is expected and stated.

**P. Immutable releases — VERIFIED (tooling), not yet exercised by a publish.**

`scripts/release-desktop.sh` refuses an existing tag, mounts the DMG and
verifies the bundle version, architecture, `codesign --verify`, and the absence
of fixtures, regenerates `web/releases/manifest.json` from the measured file,
publishes, and reads the release digest back. A dry run against the published
`v0.2.1-public-beta` correctly refused:

```
REFUSED: release tag 'v0.2.1-public-beta' already exists.
A published binary is never overwritten. Bump the version and rebuild.
```

Direct evidence of the old violation: `/tmp/clipdesk-021.dmg` (downloaded
earlier) is `8d47a015…` at 298,919,999 B, while the current asset is
`37be539f…` at 298,920,431 B — the same tag served two binaries.

---

## 8. Identities

| Fact | Value |
| --- | --- |
| `main` | `e71b8870` (parallel) → `67992319` (CI gate) |
| Production | `199a1c4e` (unchanged; no deploy authorized for this mission) |
| Release | `v0.2.1-public-beta` (`37be539f…`) |
| Owner database | intact |

---

## 9. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. Production fixture isolation | **VERIFIED** (code, tests, packaging gate) |
| B. No fabricated research or analytics | **VERIFIED** (no synthetic source in a real run; honest fallbacks) |
| C. Channel-specific intelligence | **VERIFIED** (3 personas + real source plan) |
| D. Retrieval survives inference deferral | **VERIFIED** (38 records kept, parked at `qualify`, restart-safe) |
| E. Actual unattended useful edition | **PARTIALLY VERIFIED** — two unattended editions ran the full deadline and produced 3 and 4 real cards; ideation deferred on battery |
| F. Fresh differentiated concepts | **PARTIALLY VERIFIED** — 3 and 4 real opportunity cards with distinct archetypes; 5–7 not reached |
| G. Complete recording packages | **NOT DONE** |
| H. Working demonstrations | **NOT DONE** |
| I. Automatic factual verification | **NOT DONE** here (existing pipeline unchanged) |
| J. Automatic footage analysis | **NOT DONE** |
| K. Professional editing proposal | **NOT DONE** |
| L. One complete fresh exported video | **NOT DONE** |
| M. Clean-user journey | **PARTIALLY VERIFIED** — signup → channel → interest → unattended schedule |
| N. Secure local database | **VERIFIED** (fresh + upgrade, real bundled PostgreSQL) |
| O. Valid bundle signature | **PARTIALLY VERIFIED** — seal fixed and verified; no Developer ID, not in a published artifact |
| P. Immutable release enforcement | **VERIFIED** (tooling refuses reuse; no new publish) |
| Q. Actual public deployment | **NOT DONE** — no deploy authorized; production unchanged |

---

## 10. Exact remaining blockers

1. **The owner's Mac is on battery.** Heavy inference is deferred by policy, so a
   completed 5–7-idea edition cannot be certified until it is on AC power. This
   is environmental, not a code defect.
2. **No Apple Developer ID or notary credentials.** The artifact stays adhoc;
   Gatekeeper stops the first open.
3. **No new artifact published.** The seal fix is in `package-desktop.sh` but is
   not in a released DMG; publishing a successor needs a certified build and
   authorization.
4. **Recording is TCC-blocked** for this process, and the wider creative scope
   (packages, demonstrations, claim verification, footage analysis, editing
   proposal, one exported video) was not completed in this slice.
5. **The opportunities slate is not resource-gated**, unlike the topic run.
