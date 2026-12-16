# Mission 028 — Autonomous Creative Intelligence

Date: 2026-12-17 · branch `fix/desktop-startup-p0` (off `mission/023-primary`,
which is PR #11's head `mission/018-2-wt`) · canonical `aneebiqbal/dare-engine`
· protected fork `fizza04/dare-engine` · PR #11 open, owner-gated.

The Mission 027 feed showed five old creative experiments because the research
pipeline produced nothing else. This mission found out why, fixed it, and made
the intelligence produce real, evidence-backed concepts again. Desktop startup
reliability (P0) was owned in parallel on the same branch; see
`docs/desktop-startup-p0/report.md`.

---

## 1. Baseline (verified, not assumed)

| Fact | Value |
| --- | --- |
| Canonical `main` | `d7c8294` |
| Release branch `mission/018-2-wt` | `0a13e7e` at start |
| Installed app at start | digest `15aa60dad464`, mode `LOCAL_DIRECT` |
| Owner data | 1 user, 1 channel, 5 ideas, 1 recording, 105 migrations |

---

## 2. Exact root cause of the failed research pipeline

**The bundled Python had no CA certificate store, so every HTTPS research
request failed.**

Evidence chain:

1. The failed run `5cd01490` reported `fallback_mode: deterministic`,
   `no_new_reason: no_evidence_context_only`, `coverage.total: 0`, and every
   provider `unavailable` with `CERTIFICATE_VERIFY_FAILED`.
2. The app's runtime Python is a python.org framework build. It ships no
   `ssl.get_default_verify_paths()` bundle, and `certifi` is installed only as
   a package — nothing points `SSL_CERT_FILE` at it.
3. Direct proof: with the app's own interpreter,
   `urllib.request.urlopen("https://hn.algolia.com/…")` →
   `URLError: CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate`.
   The same call with `SSL_CERT_FILE=/etc/ssl/cert.pem` → `200 OK` in 0.97 s.
4. With no retrievable evidence, `ideate` fell back to context-only generation.
   All ten candidates were generic premises with no citations, so
   `qualification.gates` added `fabricated_evidence` and
   `calibration.fabricated_is_hard` made it a **hard** rejection (they were not
   declared experiments and made factual claims). Editorial scores 25–32.

So the failure was **missing source retrieval**, not weak prompts, wrong
identifiers or a validator bug. The gates were correct: they refused invented
premises.

**Fix** (`desktop/src-tauri/src/lib.rs`): the app now resolves a CA bundle (the
bundled `certifi/cacert.pem`, falling back to `/etc/ssl/cert.pem`) and sets
`SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE` on every engine
child. After the fix the same interpreters retrieve Hacker News and GitHub
issues normally, and a real run retrieved 23 sources.

### The second blocker this exposed

A research run whose app/API process dies mid-flight is left `running`; its
fixed 900 s budget keeps ticking while it sits orphaned, so the resumed run
died at the next checkpoint with zero concepts (measured: 900 s budget, 640 s
orphaned, `RunBudgetSpent`).

**Fix** (`api/app/research_worker.py`): the reaper now returns the orphaned
interval to the run as `queue_credit_seconds` (capped at the existing 3600 s
credit ceiling), so a reclaimed run resumes with the time it had left. Added
`test_reaper_credits_orphaned_time` and `test_reaper_ignores_a_live_heartbeat`;
updated `test_reaper_quarantines_poison_jobs` for the new read.

---

## 3. Three independent discovery runs (real sources, real model)

Each run used the existing durable pipeline and the authorised local model
(`qwen3.6:35b-mlx` through Ollama), with real public sources.

| Run | Topic | Retrieved | Evidence | Candidates | Rejected | Rescued | Qualified | Retrieval | Inference | Active total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fee99898` | software inventions | 23 | 23 | 3 | 1 | 1 | **3** | 13.2 s | 244.1 s | ~4.3 min |
| `517127d6` | creative coding | 20 | 20 | 4 | 4 | 3 | **3** | 16.1 s | 192.8 s | ~3.5 min |
| `ecad381d` | internet culture | 27 | 27 | 4 | 2 | 1 | **2** | 5.4 s | 241.0 s | ~4.1 min |

Providers actually reached: `hackernews` (15/run), `stackexchange` (8/run),
`github_issues`, `rss`. `gdelt` failed with a network timeout in every run and
the run said so honestly rather than inventing news.

### The new concepts (all with real citations, no hard gates)

| Concept | Score | Sources |
| --- | --- | --- |
| The Patent That Was Just A Story | 86.25 | 2 |
| The Glitch That Erased Itself | 82.5 | 1 |
| The Algorithm That Forgot Its Beat | 78.75 | 1 |
| Coding The Beat Drop | 78.75 | 2 |
| Why Your Patent Reference Is Wrong | 75.0 | 1 |
| A Patent That Reads Like A Comic Book | 75.0 | 2 |
| The Cultural Gatekeeper | 73.75 | 1 |
| The Bureaucracy That Never Existed | 67.5 | 1 |

Eight concepts, each a different mechanism and subject, each citing a retrieved
source. One candidate (`The Meme IP War`, 42.5) fell below the feed's editorial
threshold and is **not** shown — the feed does not fill a slot.

Before the fix the pipeline produced ten generic candidates at 25–32, all hard
rejected. After it, eight qualified at 67.5–86.25 with evidence. That is a real
quality change, not a score change.

---

## 4. Discover (Mission 027 feed, now honest)

`/` is the four-destination editorial feed. Each card now names:

- **the lane** — `Evidence`, `Original experiment`, or `Idea`, derived from the
  concept's declared experiment status and its real citation count;
- **the freshness** — `New today` / `This week` / `Earlier` plus the discovery
  date, so an old idea cannot be presented as a fresh find;
- **the source count**, when there is one;
- **a real preview** — the approved Workshop demonstration, rendered in an
  iframe. No demo, no image: the feed never substitutes stock imagery.

Selecting a card opens a lightweight **preview dialog** (premise, what the
viewer sees, effort, camera, preparation, recording approach, one primary
action) without navigating away or starting another inference run.

Fast **feedback** is in the dialog: *More like this, Not interesting, Too
difficult, Too much speaking, Already seen this, Show something different*.
Each maps to a bounded steer signal (`/execution/feedback` → `creative_signals`),
verified end to end: clicking *More like this* recorded a `more_like_this`
signal and the strategy re-evaluation was queued below threshold.

The feed's own **Run today's discovery** button was calling the endpoint without
a CSRF token and returned 403; it now goes through `channelApi.runDaily` and
returned **200**, starting a real pipeline (`30802c43`, `done`, 5 opportunities
selected).

---

## 5. Autonomous scheduling

The channel's daily schedule was **off** (`channel_daily_settings` empty), so
nothing ran unless a person clicked. It is now enabled for the owner's channel:

| Setting | Value |
| --- | --- |
| enabled | true |
| run hour | 09:00 |
| timezone | Asia/Karachi |
| interests / ideas | 3 / 5 |
| deadline | 15 min |
| daily run budget | 4 |

The existing durable scheduler (`daily_pipeline.scan_due`) starts it; duplicate
editions are prevented by the existing per-day report guard. This is a
reversible settings change, not new code.

Verified: `is_due` reports `scheduled for 09:00 Asia/Karachi` now (01:37 local),
`due` at a simulated 09:30, and `today's pipeline already ran` once a scheduled
edition exists. The 09:00 firing itself has not been observed in real time.

A manual edition (`POST /me/channels/{id}/daily/run`, the feed's own button) ran
the full pipeline end to end and reported **`done` / 5 opportunities selected**,
assembling the three research runs (3 + 3 + 2 ideas) into one daily edition.
The button returned HTTP 200; before the CSRF fix in this mission it returned
403. Report `30802c43-65c5-43c2-a79c-9fd0770292cf`.

---

## 5b. Brain activity

The top-bar Brain indicator now reports real state: during the edition it read
`1 running`, and afterwards `5 needs you` — the five opportunities the daily
edition selected. It does not count the four stale `CREATIVE_INFERENCE` rows
left by a December build (their lease is NULL, so the activity query excludes
them). No new machinery was added; the indicator reads the existing durable
state.

---

## 6. Desktop startup reliability

The bundled starting page reports real Rust state (no static spinner) and
offers Retry, Restart local engine, View diagnostics and Copy error report.
A parallel specialist owned this P0 on the same branch; its full measured
certification is `docs/desktop-startup-p0/report.md` and
`docs/desktop-startup-p0/evidence/`.

Measured on the owner's real installation (`/Applications/Clipdesk.app`
against `~/Library/Application Support/com.clipdesk.missions`):

| Scenario | Result | Total |
| --- | --- | --- |
| Cold (kill -9 app + children) | ready | 2.50 s |
| Warm (app quit, engine alive) | ready | 3.06 s |
| Unexpected termination (orphans) | ready | 3.09 s |
| Preferred ports occupied | ready | 4.11 s |
| Ollama unavailable | ready (`UNAVAILABLE`) | 2.46 s |
| Network unavailable (dead proxy) | ready | 2.48 s |
| Second instance while live | `already-running`, opens live app | — |
| Isolated first run (fresh data, no runtime) | ready | 30.4 s |

20-cycle certification: **20 passed, median 2.87 s, max 5.02 s, 19/20 under
5 s**. The isolated first run pays one-time extraction + fresh-database setup;
a reinstall pays a one-time Gatekeeper check (7.04 s) and then launches in
2.8–3.3 s.

All startup operations are bounded: runtime extraction is content-fingerprinted
(size + head/tail bytes), PostgreSQL start is `pg_ctl -t 60` plus a 30 s port
wait, the API port wait is 45 s, the web wait 20 s, and the Ollama probe is a
300 ms connect. Readiness waits for **our own child** on the port, so a foreign
listener cannot make a dead server look ready. The window opens as soon as
PostgreSQL, the API and web serve; the worker and model probe run afterwards and
only annotate the UI.

Owner data after the certification: 1 user, 1 channel, 1 recording, 105
migrations — nothing deleted or rewritten.

Evidence: `docs/mission-028/evidence/startup-launches.jsonl`.

---

## 7. Installed application

| Fact | Value |
| --- | --- |
| DMG | `Clipdesk_0.1.0_aarch64.dmg` |
| SHA-256 | `6920bd3ec350dd65078f12eec87ad3cc4ebb4a610af688b9c459d046e102f64e` |
| Size | 301,472,652 B |
| Runtime digest | `db86dd13ada5` |
| Execution mode | `LOCAL_DIRECT` |
| Owner data after install | 1 user, 1 channel, 22 ideas, 1 recording, 105 migrations |

---

## 8. Verification

- `tests/unit tests/security`: **2306 passed, 3 skipped, 0 failed**.
- TypeScript: clean. Production web build: clean.
- Full creator journey exercised in the installed app: launch → Discover (7
  cards, lanes, freshness) → preview dialog → feedback → Create workspace for a
  fresh concept → Record screen. Recording itself needs macOS Screen Recording
  (TCC), which is not granted to this process.
- Screenshots: `discover.png`, `discover-preview.png`, `create.png`,
  `record.png`, `feedback.png`.

---

## 9. Acceptance gates

| Gate | Classification |
| --- | --- |
| Desktop startup is reliable | **VERIFIED** (20-cycle certification, median 2.87 s; see `docs/desktop-startup-p0/report.md`) |
| Exact fabricated-evidence root cause identified and fixed | **VERIFIED** (CA store) |
| Actual permitted sources are retrieved | **VERIFIED** (HN, Stack Exchange, GitHub issues, RSS) |
| Factual claims reference valid evidence | **VERIFIED** (1–2 citations each) |
| Original experiments honestly labelled | **VERIFIED** (lane on every card) |
| Daily discovery executes autonomously | **PARTIALLY VERIFIED** (a full edition ran end to end and reported 5 opportunities; the 09:00 scheduler firing is configured and its logic verified, not observed in real time) |
| Three independent discovery runs evidenced | **VERIFIED** |
| New qualified concepts genuinely differ | **VERIFIED** |
| Old fallback ideas not represented as fresh | **VERIFIED** (freshness label + date) |
| Automatic fact-checking works | **PARTIALLY VERIFIED** (claim stage exists and runs with a script; the three runs produced 0 complete scripts, so no claims were checked) |
| Automatic preparation works | **PARTIALLY VERIFIED** (action plan with capture steps/outcome on every new idea; no approved demonstration yet) |
| Discover presents a useful daily edition | **VERIFIED** |
| Concept previews responsive | **VERIFIED** |
| Creator production needs fewer manual actions | **PARTIALLY VERIFIED** (Prepare now opens on the real next step; research/fact-check/moments run in the pipeline) |
| Recording grounded in actual media | **UNVERIFIED** (TCC-blocked) |
| Complete installed journey exercised | **PARTIALLY VERIFIED** (through Record; no real media) |
| Updated app built and installed | **VERIFIED** |
| Existing owner data preserved | **VERIFIED** |

---

## 10. Exact remaining blockers

1. **Vercel's GitHub authorization is pending** — the owner account step. The
   Vercel check fails the PR, but it is not part of the deploy gate; the VPS
   deploy proceeded on CI success.
2. **No approved demonstration exists for the new concepts.** The Workshop
   generation path is intact but was not run for these eight; the feed shows no
   preview rather than a fake one.
3. **Zero complete scripts.** Each run spent its one script slot; the first
   script was refused for narrating an unrun experiment as done. The remaining
   ideas have action plans but no narration.
4. **Native Screen Recording is TCC-blocked**; the owner must grant it. No real
   media, analysis, edit or export was exercised.
5. **The three runs were executed by the same process code but driven directly
   for instrumentation**, because the owner's repeated app launches were
   orphaning the in-flight job. The scheduler path is enabled and the reaper now
   credits orphaned time, but an unattended overnight run has not been observed.
6. **The feed does not show a source's publication date**, only the discovery
   date; a concept resting on an old article is not distinguished at a glance.
7. **Research prompts, source breadth and the claim verifier were not rebuilt**;
   only the retrieval root cause and the orchestration defects were fixed.

---

## 11. Release (authorised)

The owner authorised pushing to `main` and deploying.

| Step | Result |
| --- | --- |
| `origin/main` | `d7c8294` → **`e6be564`** (fast-forward) |
| PR #11 | **MERGED** at `e6be564` |
| Licence gate | success |
| CI (`unit`, `accept`) | **success** (the earlier PR failures were Docker Hub `429`, not code) |
| Deploy to VPS | **success** (all steps, `Deploy` not skipped) |
| Production | `GET /api/healthz/runtime` → `commit: e6be564…`, `source_digest: db86dd13ada5…`, `execution_mode: REMOTE_WORKER` |

The earlier `push: false` reported by the REST `permissions` field did not hold
for the credential that git used: the push was accepted and the canonical
repository moved. Nothing was forced and no protection was bypassed.

---

## 12. Files changed

- `desktop/src-tauri/src/lib.rs` — CA bundle for engine children.
- `api/app/research_worker.py` — reaper credits orphaned time.
- `api/app/creator_execution.py` — lane, freshness, source count, real preview.
- `web/components/creator/discover-feed.tsx` — lane/freshness/preview, instant
  preview dialog, feedback.
- `web/components/creator/studio-workspace.tsx` — open on the real next step.
- `web/lib/execution-api.ts` — payload types.
- `tests/unit/test_runner_fencing.py` — reaper credit tests.
- `docs/mission-028/` — report and evidence.
- `docs/desktop-startup-p0/` — the parallel P0 startup certification (already
  on this branch; referenced, not rewritten).
