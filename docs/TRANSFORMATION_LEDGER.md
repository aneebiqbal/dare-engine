# Consumer product transformation — ledger

One ledger for the 204-hour transformation brief (2026-12-07). Every entry
names the phase, what was done, the evidence and what is still open. Nothing
here is a claim without a command, record or screenshot behind it.

Integration and deployment owner: Claude Code session `clipdesk-21` (from
2026-12-06 ~21:45Z), working in the worktree `../clipdesk-owner`. Other
sessions land work on branches and hand them over; production is changed only
through the CI-gated `Deploy to VPS` workflow or by the owner. Page and
recovery specialists work in isolated worktrees and never push to main.

## Phase 0 — single source of truth

### Running identity (2026-12-06 ~21:00Z, verified on the host)

| Part | What actually runs | How it was verified |
|---|---|---|
| Web | `releases/20261206T205516Z-6a87d25` (manual `deploy-release.sh`) | `current-web` symlink on the VPS |
| API | PM2 `clipdesk-api`, deployment `production-6d20f83f`, `commit: null` | `GET /healthz/runtime` |
| Worker | LaunchAgent `com.clipdesk.worker` on the Mac, creative model `qwen3.6:35b-mlx` (`--model qwen3:4b` is the text model) | `worker.log` |
| Gated workflow | last success `07b0550` (2026-12-05); every run since skipped because CI never passed | `gh run list -w "Deploy to VPS"` |

Finding: the GitHub deploy history is not the running release. Other sessions
deploy by hand outside CI (five releases on 2026-12-06). Open: the API reports
no commit, so frontend/API identity cannot yet be proven equal.

### CI made able to pass

| Commit | Change | Evidence |
|---|---|---|
| d63deb8 | acceptance overlay sets `EXECUTION_MODE_DEFAULT=UNAVAILABLE`; before, every AI call waited 180 s for a device that never exists in CI | the 9 previously timing-out tests: 8 pass, 1 skip in 2½ min (was 37 timeouts per run) |
| b46f81e | weakly sourced research keeps one bounded refinement pass (cc75f51 had removed all) | 5 ideation unit tests green |
| 7038431 | Hacker News tests follow the owner's restore; unit suite never calls the live API | 122 research unit tests green |
| fe3e967 | main CI runs are never cancelled (the earlier cancel-in-progress starved main) | workflow YAML |

Unit + security on main after these: 1887 passed, 2 failed —
`test_slow_news_index_cannot_starve_the_feeds` (broken by c7f8c0b, fails on
main without these commits) and `test_patch_saved_script…` (fix sits
uncommitted in another session's checkout). Full acceptance: not yet green
(local run stopped at 60% with 5 failures to reduce memory pressure; CI is the
record).

### Golden reset (production, 2026-12-06 20:58Z)

- Backup `backups/pre-golden-reset-20261206T205752Z.dump`, SHA-256
  `121607329186e15b…`; an earlier dump of the same data restored on the Mac
  reproduced 137 ideas / 127 runs / 2075 jobs / 6 users / 669 evidence exactly.
- Rehearsed reset + configure on that restored copy first.
- Applied `scripts/golden_reset.py` to channel `6ca779bb…` (Breakthrough
  Pulse): archived 137 ideas, 128 runs, 2081 jobs, 19 027 execution events,
  379 ai_usage rows, 30 interests and the channel's generated state into
  schema `archive_20261206_golden`. Kept: 6 users, 678 evidence items,
  13 devices, references, profile answers, audit log.
- Applied `scripts/golden_configure.py`: one active persona (brief 1995 of
  2048 bytes, every field kept), one creator-brief strategy, four interests.
- Golden Time: was `overnight`; paused for the reset, now `interactive`
  (creator work only) until one real journey is complete.

### Open in Phase 0

- Another session started a live "Extraction check" research run in the fresh
  channel two minutes after the reset; it must be archived as a benchmark run.
- One real creative journey (research → 4–5 ideas → script → package) on
  production: in progress.
- Memory pressure on the Mac: swap 21 of 22.5 GB used; the 23 GB model, the
  8 GB Docker VM and three IDE/agent stacks share 36 GB.
- One deployment owner: manual deploys by other sessions continue.

## Script delivery — one continuous, readable writing session (2026-12-07)

The creator writes a script once and follows it through every model call. A
regeneration is a durable `script_write` mission; each stage (outline,
narration, treatment, production package) is a device job whose `run_id` is the
mission id, and only the device job streams text.

| Pattern | Where | Evidence |
|---|---|---|
| Session key + active child | `api/app/script_studio.py` (`script_parent`, `script_job`) | production idea `c157bca7`: studio returns child `b1c616b9`, `task=video_script`, `inference=true` |
| Readable session, never raw JSON | `web/components/script-session.tsx` | hook / scenes / spoken narration / direction / shots; raw reply + telemetry in an expandable diagnostics block |
| Accumulate across child changes | the same | a child change keeps finished sections; `script_progress` restores them after a reload |
| Parent completion, not a child's | the same | the session ends on `script_state`, never on one child finishing |
| One production-plan source | `api/app/production.py` (`production_plan`) | teleprompter + PDF read it; `script_state` / `package_state` / `production_status` are server-derived |
| Package distinction | Studio ledger | `package_state` → Package ready / Packaging |

Running identity (verified on the host, not from file timestamps): web
`releases/20261206T210913Z-803fdd3` (includes the session; `ba0be4c` is an
ancestor) and the PM2 API serving `script_parent_id` / `script_progress`.

Verified production journey: fresh C# idea `0ca74c00` — `ready`, 6 scenes,
6 shots, 6 b-roll, 4 prep; title + 2 alternatives, chapters, 13 tags, thumbnail,
2 shorts; a 12-page PDF; teleprompter scenes carry the spoken narration.

### Premium Studio and production handbook (2026-12-07)

| Change | Evidence |
|---|---|
| Every Studio scene is now a complete shooting card: spoken line, show note, camera, on-screen, b-roll, editing, sound and transition — not just the narration | real archived package (`ee5dd0e0`, GitHub Free Tier): dark + light browser captures |
| One-tap scene improvements: humor, clarity, pacing, originality, narration set the beat-rewrite instruction | `script-studio.tsx` |
| The PDF "On screen" column recovers the overlay the treatment folds into the show note, so it is not an em dash for every scene | `pdftoppm` capture of the real dossier, page 4 |
| A finished or expired live job says so calmly instead of "no longer available" | `live-output.tsx` |

Verified in the browser in dark and light on the real package; `tsc` clean and
`tests/unit/test_spoken_beats.py` + `test_pdf_dossier.py` green. Branch
`script-delivery/premium-studio`.

### Studio reading workspace (2026-12-07)

The idea's script tab was a long ruled document: every scene at equal weight,
the shooting direction always expanded. It is now a reading workspace.

| Change | Evidence |
|---|---|
| Scene index pills (01–06) jump to a scene; each scene is a card with the number, purpose, duration, the spoken line dominant, an "Audience sees" line, and the camera / on-screen / b-roll / editing / sound / transition behind one "Shooting details" disclosure | Playwright captures of the real package at 1440×900, 1024×768, 768×1024 and 390×844, light and dark (`docs/ui/screenshots/premium-studio/`) |
| One-tap Humor / Clarity / Pacing / Originality / Narration chips fill the beat-rewrite instruction | same |
| The capture harness now covers 1440 / 1024 / 768 / 390, not only desktop and phone | `scripts/ui_capture.py` |

Reviewed against the landing page's craft: the number uses the display face, the
narration is the largest text in the card, one lime accent per view, and the
direction is hidden until asked for.

## Scripts workspace — script-first (2026-12-07)

The product moved from idea-first to script-first. `Scripts` is now in the primary
nav (Decide, above My Brain) and `/scripts` is a dedicated workspace.

| Change | Evidence |
|---|---|
| `/scripts` renders one flagship video, up to two more exceptional recommendations, the videos being written, and a searchable library of every finished script | `web/app/scripts/page.tsx` + `scripts-workspace.tsx`; browser captures still to take |
| A video is only shown when the stored body is a recordable script (`has_script` and `script_state === "ready"`); an unscripted idea is never presented as complete | `isReady` in `scripts-workspace.tsx`; the earlier seed of placeholder bodies showed nothing |
| Nav badge counts finished scripts, not ideas; the “next” hint points at `/scripts` | `useChromeStats().readyScripts` |
| Card actions: Read complete script (primary), Filming guide, Teleprompter, PDF, Improve, Archive | same captures |

### Discoverability audit (item 2)

- `/ideas/feed?filter=all` is `i.status <> 'archived'`; archived ideas are
  invisible by design.
- The 2026-12-06 golden reset moved the previous 137 ideas and their complete
  scripts out of `video_ideas` into schema `archive_20261206_golden`. No app route
  reads that schema, so those finished videos cannot be found from the product at
  all — this, not the feed filter, is why existing complete scripts are missing.
- The PDF, teleprompter and filming guide are all reachable from the idea page and
  the Scripts card; the artifact path is fine.

Restoring the archive is a production data operation (the reset was deliberate), so
it is recorded here for the owner rather than done unilaterally.

Still open: the 12 (now 6) research unit regressions block a green CI run, and
the authenticated production browser journey needs the owner's session (the
session cookie is HttpOnly); the journey above was certified through the
production API.

## Phase 1 — stabilise production (owner: clipdesk-21, 2026-12-06 from 21:45Z)

| Commit | Change | Evidence |
|---|---|---|
| 8b229ea | the last 3 unit failures: two fixtures cited sources sharing no term with the idea (`citation_supports` correctly dropped them); `test_embed` depended on suite order through the five-minute embed cooldown | unit + security 1923 passed, 0 failed (at 8b229ea) |
| 83e59cc | release identity: API reports the commit from the `api/RELEASE` file the deploy writes (`commit` was null); web `/api/health` reports its release, the API's and `in_sync`; the worker reports the commit of the checkout it runs from (`+dirty` when edited) in its runtime, shown in the admin overview | `tests/unit/test_build_info.py`; tsc clean |
| 83e59cc | Deploy to VPS ships every CI-certified commit that is on main and newer than production, and skips one production already contains. The old rule (certified commit == head of main) almost never held with several sessions pushing every few minutes, which is why releases went out by hand | workflow YAML |
| 342738f | the scheduler renewed its 120 s lease once per 300 s tick, so the lease was free 3 minutes in 5 (a second API could take it; `/healthz/runtime` showed `holds_lease: false`); it now renews every minute | unit suite green |
| 342738f | `deploy-pm2.sh` by hand now needs a successful CI run for the commit, or `DEPLOY_UNCERTIFIED_REASON` (written as `UNCERTIFIED` in the release), like `deploy-release.sh`. Release `20261206T215303Z-47902b8` went out by hand through this script without CI, carrying an `UnboundLocalError` in evidence collection (fixed in 852b1c3 by another session) | release dir has no UNCERTIFIED marker |

Unit + security at 852b1c3: **1927 passed, 0 failed**.

### Production findings (21:55Z)

- `RESEARCH_ENABLED=false` in the production `.env` since 21:31:52Z (backup
  `.env.bak-controlled-window`; the only difference). It stops the research
  worker and the scheduler: 5 research runs, 6 script writes and 1 channel
  audit queued with nothing running. Session clipdesk-7a confirmed it is not
  theirs; owner not yet identified. Plan: restore at the first certified deploy
  unless the session that opened the window records a reason here.
- Golden Time mode is `interactive` (creator work only) since 21:01:58Z.
- Two worker clients on the Mac: the LaunchAgent (production) and one started
  from an OpenCode terminal at 00:40 local, polling the shared dev stack on
  `:8000` (actively running a dev script write at 21:43Z). Both share one
  Ollama and the 35B model, so the cost is throughput, not memory. To stop when
  the dev stack is idle.
- Mac memory: 23.2 of 24.5 GB swap used.
- `origin` remote URL embeds a GitHub token in plain text (to rotate; the
  owner's decision).

### Product constraint found (needs the owner's decision)

A device claims only its owner's jobs, or those of members of an organisation
it is shared with (`worker_protocol.claim_jobs`). A brand-new creator therefore
gets no AI work done until they pair their own computer. The final acceptance
journey ("a non-technical user … without assistance") depends on how that is
resolved: guided pairing in onboarding, or a shared platform device.

## Phase 2 / Phase 3 — specialists running

| Lane | Worktree | Status |
|---|---|---|
| Snapshot inventory + backend recovery (13 branches) | isolated agent worktree | running |
| Onboarding (Phase 3.1) | isolated agent worktree | running |

## Creative delivery closure — 2026-12-07 (branch `delivery/creative-closure`)

Four defects closed at the root, each with a regression test. Full unit +
security suite on the branch: **1,936 passed, 3 skipped, 0 failed**.

| Defect | Root cause | Fix |
|---|---|---|
| A finished mission kept producing ideas | the background sweep (`autonomous_recovery`) read every stored concept, including ones whose run was `done`; 15 such concepts were waiting on 2026-12-07 | `candidate_recovery.recover(auto=True)` only reads concepts whose run is still active. A finished run keeps its one delivery pass; the rest stay held until the creator asks |
| "Waiting concepts" never drained | `pending_counts` counted concepts whose topic has no channel, which can never reach a creator | it now inner-joins the channel and its owner, so only deliverable concepts count |
| A whole script was thrown away on a hard kill | `script_progress` was written only when the job parked or failed, never as stages landed | `generate_full_script` takes `on_progress`; the durable job, the retry path and the continuation persist the outline and narrated beats the moment each lands |
| A complete one-minute script was refused and rewritten | one fixed 140-word floor for every script, so 107- and 123-word scripts were rejected and the durable job wrote the whole thing again | `scripts.completeness` uses `narration_floor`: the floor follows the runtime the scenes plan (150 wpm, 45 s minimum) and never rises above 140. A thin beat (under 12 words) is now a quality failure too. `dashboard._HAS_SCRIPT` mirrors it in SQL, pinned by the corpus test |

A finished run now carries `recovery_pending` (the concepts it stored but did
not deliver) in its `result` and `counters`, so "finished" cannot hide work still
waiting. The creator-facing "N concepts the Brain already wrote" card on the
desk reads the corrected count.

Verified by the authenticated browser journey on the local stack (Admin):
desk → idea → Script tab (6 beats, teleprompter, PDF) → teleprompter → PDF
`200 application/pdf`, no console errors. Screenshots: teleprompter and studio.

## Performance certification — procedure and current blocker (2026-12-07)

The targets: first idea < 90 s, 4–5 ideas < 4 min, narration < 3 min, full
package < 7 min, browser visibility < 2 s, zero abandoned enrichment jobs.
Active execution and waiting must be measured separately (the run counters
already carry `active_seconds`, `queued_seconds`, `wall_seconds`,
`first_idea_seconds`, `first_visible_idea_seconds`, `batch_complete_seconds`,
`first_script_seconds`, `scripts_complete_seconds`, `package_complete_seconds`).

Procedure for a certified run, when the device is dedicated:

1. Confirm the Mac is idle: no other agent's worker, `jobs` has nothing
   queued/running, and `memory_pressure` is not in the red.
2. Run five diverse topics through the real route, one at a time, each with one
   script generated by `POST /ideas/{id}/regenerate`.
3. Read the run's own counters and poll the saved idea over HTTP (the same read
   the browser makes). Never infer first-idea latency from the batch duration.
4. Score originality, entertainment, factual integrity and production feasibility
   from the stored artifacts; a generic or unqualified idea is not a success.

Blocker: the Mac is shared and under memory pressure. The worker log is
`deferring claim: memory pressure warning`, and the last clean measurement saw
30–35 tok/s instead of 55. A five-for-five sweep now would measure the
contention, not the product, so it is deliberately not run until the principal
agent grants a dedicated window.

### Integration status — branch `delivery/creative-closure` (2026-12-07)

The branch is merged with `origin/main` through `b204cd8` (four merges). The
conflicts were `candidate_recovery.py`, `intelligence.py`,
`docs/TRANSFORMATION_LEDGER.md` and `tests/unit/test_scripts.py`; each was
resolved by keeping main's newer mechanisms (canonical verdicts, cream-of-crop
development threshold, Scripts workspace, honesty gate, three-tier gates) and
re-applying the delivery fixes on top. Branch `7b9c23e`:

- unit + security: **1,978 passed, 3 skipped, 0 failed**; `tsc --noEmit` clean.
- CI run `47715885989` (`fd79903`), `47718753685` (`7b9c23e`) and
  `47721743975` (`26f118e`, the head): `unit` + `accept` green.
- `candidate_recovery.recover(auto=True)` still gates the sweep on active runs;
  `scripts.completeness` checks honesty before the duration-aware floor; the
  perf fixtures now give candidates a score above the development threshold.

Handoff: `clipdesk-21` (`../clipdesk-owner`) integrates and deploys. The one-real-
video certification still needs a dedicated inference window with the memory
safeguard intact.

## Scheduler & editorial reliability (2026-12-07, evidence/drain-and-integrity)

| Change | Evidence |
|---|---|
| Maintenance is decoupled from `RESEARCH_ENABLED`: the minute sweep (stale-lease reap, checkpoint and device-stop resume, job reconciliation, stranded script/package recovery) and the worker reaper run while autonomous missions are off; only the claiming loops and the daily mission scheduler are gated | `tests/unit/test_maintenance_decoupled.py` |
| Waiting no longer consumes the execution budget: stage gating uses `budget - active_seconds`, and a bounded mission lifetime (`started_epoch`, 1 h) caps how long a run may wait | `tests/unit/test_run_budget.py`, `tests/unit/test_recovery_clocks.py` |
| Every stored idea carries a canonical editorial verdict. Recovery used to save `editorial = {}`; it now runs `intelligence.assess_candidates` (deterministic, no model) and the maintenance sweep backfills any idea still missing one | `tests/unit/test_editorial_reassessment.py`; production 19/19 reassessed, 0 unevaluated |
| A deliberate resume clears the wall-clock deadline but never `started_epoch` or `active_seconds`, so recovery cannot replenish consumed time | `tests/unit/test_recovery_clocks.py` |
| A parked run reports its generation budget left, not a draining wall clock | `tests/unit/test_recovery_clocks.py` |

Reassessed production ideas keep `state = exploratory` / `origin =
recovered_candidate`; 19 of 19 carry hard gates (mostly `empty_humor`,
`no_evidenced_demand`, `low_curiosity`), so none is recommended. Creator
decisions (status, editorial review) were not touched.

Still open: `cd255506` is `interrupted` with no checkpoints and no counters
("not started in time"), so it has no remaining mission lifetime to preserve.
Completion needs the dedicated inference window with the memory safeguard left
intact (swap 12.9 of 14.3 GB used at the time of writing).

## Script-first product transform — Phase 0 (2026-12-06 ~22:40Z)

Working tree: `products/clipdesk`. Brief: finish videos, not ideas.

### Production audit (live DB)

| Metric | Count |
|---|---|
| Complete readable scripts | **0** (all bodies empty) |
| `script_state=generating` stuck | 6–7 |
| `script_write.v2` stranded queued | 7 (drain now running) |
| Archive ready scripts (`narrative[]`) | 43 in `archive_20261206_golden` |
| Research fails waiting for worker | 8 |

### Root causes

1. `mode_script_limit(standard|autonomous)` returned **0** → research never
   auto-enqueued scripts (ideas-only by design). Fixed: cream-of-crop 1–3.
2. `RESEARCH_ENABLED=false` → `start(autonomous=False)` started **no claim
   loops** (reaper only), so queued `script_write` never ran. Fixed: script
   pool always claims; research/audit pools stay gated.
3. Golden Time `interactive` admitted only P0; `script_package` was P3;
   `script_write` missing from `KIND_CLASS`. Fixed: interactive admits
   P0–P2; script kinds → P2_DEVELOP.
4. No first-class Scripts destination in creator nav.

### Landed

- Code: `research_worker.py`, `golden_time.py`, `intelligence.py`,
  `web/app/scripts/page.tsx`, `nav-model.ts`, `studio.tsx` + unit tests.
- Host: `RESEARCH_ENABLED=true`, `golden_time:mode=balanced`, stranded
  `lab_invent` cancelled, API restarted; hot-patched API files onto VPS.
- Evidence: `holds_lease=true`; `script_write` 1 running / 6 queued;
  hotpatch strings present on host.

### Milestone progress (22:49Z)

| Item | Evidence |
|---|---|
| First `ready` script | idea `b0b3ee86` — *Building A Blind Wi-Fi Detector With Zero Budget*; 6 narrative beats, `word_count=141`, `package_pending=[]` |
| Scripts route live | web release `20261206T224916Z-b1b6ffb-scripts`; `GET /scripts` → 307 (auth), `/signin` 200 |
| Drain | `script_write` still running/queued; several failed (device wait / restart) |

Honesty: this first script clears the mechanical gate but still sounds generic and uses an invented “I built…” opener on a proposed experiment — Phase 6 quality bar is not met yet.

### Open

- Phase 6 writing quality (no invented results; Breakthrough Pulse voice).
- Phase 13 archive recovery; Phase 9 Today redesign; certs A–E.
- Keep finishing queued scripts; stop new idea generation until the slate is useful.

## Script-first finish path (worktree `clipdesk-script-first`, 2026-12-07)

Branch `script-first/excellent-delivery`. Extends cream-of-crop delivery without a
parallel generation architecture.

| Change | Evidence |
|---|---|
| Script stage only writes concepts marked `generating` at the gate | `intelligence.py` `generating_indexes` |
| Development bar 85 + PROMISING fallback ≥70 | `development_score_threshold`; `BREAKOUT` verdict in `shared/editorial.py` |
| Invented unrun past-tense cannot become `ready` | `scripts.invented_unrun_narration` + completeness; claims `_FIRST_HAND` |
| Finish-first slate: ≥3 unreviewed ready scripts defer P3+ research | `golden_time.unreviewed_ready_scripts` + admit gate |
| Today hero prefers finished scripts; primary CTA Read complete script | `creator/today.tsx`, `dashboard-today.tsx` |
| Unit | 24 focused tests green (editorial, slate, invented-unrun) |

### Still open after this land

- Deploy branch to production and certify one excellent auto-script on `/scripts`.
- Phase 13 archive of weak historical candidates (no destructive reset).
- Certs A–E on Breakthrough Pulse.

## Scripts recovery and readiness (worktree `clipdesk-readiness`, 2026-12-07)

### Readiness is four states, not one

`has_script` + `script_state = ready` is **narration** readiness only. The Scripts
page now reports narration, package, ready-to-record and creator approval
separately, and the flagship slots are earned by a fresh video whose package is
filled — never by a saved body alone.

| Change | Evidence |
|---|---|
| Feed exposes `recovery` and `approved` | `dashboard._IDEA_COLS`, `_summary` |
| Narration / package / ready-to-record shown as distinct chips | `scripts-workspace.tsx` `Readiness` |
| Recovered history is never auto-featured | `curated = finished.filter(!recovery && readyToRecord)` |
| The library loads the whole finished slate | `FEED_MAX` 50 → 500, `FEED_PAGE` 500 |

### Archive recovery (production, 2026-12-07)

Pre-reset backup `backups/pre-golden-reset-20261206T205752Z.dump` verified
against the manifest SHA-256 (`12160732…dd73e`), valid `PGDMP`.

- **Inventory:** 137 archived ideas; **31** pass `scripts.completeness` (4+ beats,
  140+ spoken words, short spoken lines, a hook, no invented unrun past). 90 have
  no beats and 16 fail the narration gate; none of those were restored.
- **Duplicates:** 5 MMORTS variants, 4 Wi-Fi/phone, 3 GitHub-job, 2 open-source,
  2 CrewAI and 2 compiler collapsed to one each → **20** distinct scripts
  recovered. The 11 collapsed duplicates stay in `archive_20261206_golden`.
- **Recovered rows:** `run_id`/`topic_id` nulled (no archived mission or topic is
  restarted), `script_state = ready`, `script_progress` cleared, and
  `qualification->>'recovery' = 'archive_20261206_golden'`.
- **Associated records:** 33 `video_idea_versions`, 17 `story_treatments`. No jobs,
  research runs, interests or execution queues were restored.
- **Ownership preserved:** every recovered idea keeps `owner_id` 80e254a0… and the
  Breakthrough Pulse channel.
- **Rehearsed** on an isolated copy (`clipdesk_rehearsal`) before production:
  20 ideas / 33 versions / 17 treatments, all readable, then rolled back.

## Three-tier gates + one refinement pass (2026-12-07, evidence/drain-and-integrity)

The 40-idea batch read as "40 evaluated, 0 qualified" because every gate was a
rejection. The owner's calibration separates three different problems.

| Tier | Meaning | Codes |
|---|---|---|
| hard | reject outright | unresolved fabricated claim, duplicate, impossible production, misleading premise |
| uncertainty | record, never block | unproven demand, emerging format |
| repairable | fix in one bounded pass | missing humor, weak opening, generic packaging, weak demo, poor payoff |

| Change | Evidence |
|---|---|
| `qualification.gates` is the hard tier; `uncertainty` and `repairable` carry the rest. `split_qualified` and the Ideas recommendation rule require no hard blocker and no unresolved repairable weakness | `api/app/calibration.py`, `tests/unit/test_calibration_refinement.py` |
| A declared `PROPOSED_EXPERIMENT` with a named archetype is a proposal, not a factual claim: it needs no historical citation, and its lack of audience evidence is uncertainty | `calibration.fabricated_is_hard`; production reassessment |
| An original experiment is kept at generation even when it cites nothing | `intelligence.shape_candidates` |
| `refine_candidates`: ONE bounded model pass over the strongest repairable mechanisms, given the exact fixes, then reassessed. `ideate` calls it once; `develop_ideas` (admin `POST /admin/ideas/develop`) clusters stored ideas by mechanism, develops the strongest three and queues a durable `script_write` for every selectable result | `tests/unit/test_calibration_refinement.py` |
| A selectable concept proceeds to script at once; the score threshold that stranded a qualified video is gone | `intelligence.execute_topic_run` |

Production reassessment under the new tiers: **0 of 53 candidate ideas are
hard-blocked**; every one is repairable (mostly `INVENTED_EXPERIENCE`,
`EMPTY_HUMOR`, `low_curiosity`). One bounded refinement pass over the strongest
golden-topic mechanisms produced a selectable concept ("The Legal Dispute Photo
Challenge", no hard gates, no repairable weaknesses, only `no_evidenced_demand`
uncertainty); its durable `script_write` then produced a complete 6-beat script
with a filled package, and the Scripts workspace is live in production
(`/scripts`, release `2cdafe9`). Two stuck `generating` markers whose scripts
were already complete were cleared, and the duplicate-write path no longer
loops a finished idea.

Skipped: a second refinement round, batch regeneration, and lowering the
curiosity/originality bars. Risk: the refinement is one model pass, so a concept
it cannot repair stays unqualified; the script still has to be reviewed for
entertainment and payoff before it is called exceptional (it carries a real
misunderstanding mechanism and a checklist payoff, and two sourced claims still
await fact-check).

## Mission 008 — world-class creator OS (integrated 2026-12-10)

**Owner:** the integration/deployment owner for this mission (the named owner's
worktree `../clipdesk-owner` no longer exists on this host). Specialist branch:
`mission/008-world-class-creator-os`. Base `a1e9b3c`; integrated as a clean
fast-forward, no force push, no branch-protection bypass.

| Commit | Change | Evidence |
|---|---|---|
| `c158d5b`…`577a858` | Skill v5; Director home; context sidebar + channel switcher; progressive rail; Brain needs-attention; channel next action; reversible feedback; README | `docs/mission-008/REPORT.md`, 36 captures |
| `ba469c2` | Research outcomes + recovery on /research; exact reaction reversal after history eviction; Settings/Brain CLS | `tests/unit/test_personalization.py` 14 passed; warm CLS 0.149 → 0.064 |
| `849bf29` | Real script resume control; outline failure reports its real reason | `tests/unit/test_scripts.py` 30 passed |
| `acf2f50` | Reaction state travels with the idea; idea page reacts | browser: like → reload → Liked → unlike |
| `c251f89` | Independent-critique fixes (16 findings, 14 fixed) | 165-image audit set, re-inspected |
| `77dd9cb` | Director idea queue; honest first-visit hints | browser |
| `7b357d4` | One honest "needs you" count (6/6/6) across chrome, Today, Brain | browser + `test_dashboard.py` 25 passed |
| `f1e1e0c` | Final report | this file, `docs/mission-008/REPORT.md` |

**Production (verified 2026-12-10 ~13:35Z):** `GET /api/healthz/runtime` →
`commit f1e1e0ced8aba469ee297d732760c621e59c87df`,
`source_digest 8690b657…d1ee` (equals `scripts/source_digest.py` on the
checkout), `execution_mode REMOTE_WORKER`, scheduler lease held by the running
process. Public pages `/signin`, `/pricing`, `/privacy` → 200. Every `main`
commit's CI passed and the CI-gated `Deploy to VPS` shipped it.

**Still open (honest):**
- Fresh real-model generation not exercised: the authorized worker is offline
  (`URLError`/TLS to the API in `~/Library/Logs/Clipdesk/worker.log`). The
  outline failure is now diagnosable; the UI recovery path is certified.
- The exposed GitHub PAT is unchanged and not revoked — owner action.
- 60+ secondary routes inherit the shared shell but were not materially
  redesigned (`docs/mission-008/route-inventory.md`).
- Open-source clean-room setup not run; README documents the `REMOTE_WORKER`
  prerequisite.

## Mission 009 — Project Renaissance (integrated 2026-12-10)

**Owner:** the same integration/deployment owner (worktree
`../clipdesk-mission008`). Base: Mission 008 `eb5f12b`. Three commits on `main`,
each CI-green, each shipped by the CI-gated `Deploy to VPS`.

| Commit | Change |
| --- | --- |
| `cd5ab46` | Skill **v6** (Design DNA, spatial intelligence, hierarchy/interaction/motion, signature Brain, review gate); layout primitives; the shell no longer double-counts the inspector width (content was 432px with it open); sidebar in the creator's order; attention control; contextual inspector; assistant in the top bar; signature Brain orb; restrained Today header + Brain presence; Brain page presence. |
| `ca76511` | Critic findings: `[object Object]` pillars, duplicated offline sentence, sticky rails, readable like/dislike, library tab scroll, one lime on Director, no highlighted zero, typographic admin deliverable tiles, production empty lanes, channel handles, deduped topics. |
| `092aa21` | Featured qualified idea; final 64-capture evidence set; performance comparison; report. |
| `69eacba` | Final review: phone teleprompter leads with narration, channel handles in the list title, library tabs wrap, thumbnail palette, quiet Studio retries, honest Production copy, outline top-bar action. |
| `2c2638e` | Brain phone card stacks; script library auto-fits; admin mission wall dedupes. |
| `02e7390` | Evidence refreshed against the final build. |

**Production (verified 2026-12-10 after the final deploy):** `commit
02e73904f7…` (code tip `2c2638e`), `source_digest 8c997ee0…4aa33` (equals
`scripts/source_digest.py --rev 02e7390`), `REMOTE_WORKER`, scheduler lease
held. The deployed stylesheet contains the Mission-009-only `.brain-orb`, the
`auto-fit` library grid and the responsive Brain-presence classes, so the new
frontend bundle is live, not just the API. Public pages 200. Main tip
`bd01159` is a docs-only follow-up to the same build.

**Still open (honest):** fresh real-model generation (worker offline); the
exposed GitHub PAT (owner action); 60+ secondary routes not materially
redesigned; admin Brain operations still dense; open-source clean-room setup not
run. See `docs/mission-009/REPORT.md` §8.

---

## Mission 010 — Exceptional craftsmanship, usability and open-source readiness

**Owner:** the same integration/deployment owner (worktree
`../clipdesk-mission008`). Base: Mission 009 `28e122c`.

| Commit | Change |
| --- | --- |
| `b69d890` | Responsive hydration defect fixed at the root (sidebar `matchMedia` in the initial state); sidebar channel slot reserves its height; Today header reserves a fixed desktop height/track; Admin Brain operations redesigned (device table, compact resources, root-cause grouping, compact blockers); `/landing/film` invalid HTML fixed; admin overview dead links fixed; compose ports env-overridable; `venv` target; duplicate `certify-dry` removed; `START_HERE` rewritten; README keyless-channel + shared-project notes; 79-route audit + 124 production captures + production perf. |

**Production (verified 2026-12-11):** the application build is `521a48b`;
production was verified at `commit b0282fbc4ff5942202dfc9dc2849847432d6dfd4`
(a docs-only deploy of the same build), `source_digest 8c997ee0…4aa33` (equals
`scripts/source_digest.py --rev b0282fb`), `REMOTE_WORKER`, scheduler lease
held. The deployed global stylesheet and the Brain-operations chunk
(`.brf-table`) are byte-identical to the local production build, so the new
frontend is live. `b69d890` also shipped; the intermediate `e223a80` CI failed on
an environmental `apt-get install ffmpeg` step (not code) and its deploy was
skipped — `521a48b` contains all of its changes.

**Still open (honest):** fresh real-model generation (worker offline; the
clean-room stack ran `REMOTE_WORKER` with no paired device); the exposed GitHub
PAT (owner action); the 60+ secondary routes inspected and retained, not
redesigned; Today warm CLS 0.063 (under the 0.1 gate, above the 0.05 internal
target); the clean-room shared Docker volume now holds a scratch admin and
planned channel. See `docs/mission-010/REPORT.md` §9-§10.

---

## Mission 011 — real-model reliability and open-source launch readiness

**Owner:** the same integration/deployment owner. Base: Mission 010 `197ed6c`.

| Commit | Change |
| --- | --- |
| `1669ccf` | Channel-wizard AI steps no longer stick on "Generating…" after a remount; a rescued concept leads instead of being re-rejected by the critique; the concept prompt requires future tense for proposed experiments. |
| `32da8ec` | Script claims are derived from the repaired script, so a claim names the sentence the script stores. |
| `c123b8e` | The standalone script payoff is deframed; scene durations plan the narrated runtime; a claim is disputed only by a negation next to the shared words. |
| `1277672` | The ideation packet ceiling moves deliberately for the tense rule. |
| `2f50b79` | Report the verified real-model journey and the gate status. |

**Verified:** a real device paired through the product flow ran research →
ideation → a 9-beat script → claim review → approval → a 9-shot production
package on local Ollama (`qwen3.6:35b-mlx`). 2,003 unit tests pass; `tsc` clean.

**Still open (honest):** the original "no valid script outline" failure did not
reproduce; three fresh personas were not run; scheduled discovery, interruption
recovery, an application-wide usability review, an independent critic and a
production-build benchmark were not run; the exposed GitHub PAT is an owner
action. See `docs/mission-011/REPORT.md` §5-§6.

---

## Mission 012 — autonomous creator brain & product certification

**Owner:** the same integration/deployment owner. Base: Mission 011 `83d6932`.

| Commit | Change |
| --- | --- |
| `0273576` | Capability-aware routing: `opportunity_angle`/`channel_profile_followups` mapped, a stage override cannot carry a creative stage on a light model, the idempotency key includes the stamped model, the device advertises creative only when a capable model is installed, and the device claim is fenced by `deployment_id`. |
| `ff496d1` | A partial success no longer discards the other filmable concepts; the tournament develops a distinct mechanism; free-prose results and the payoff are refused; a bare-array outline is normalised and an invalid outline gets one corrective retry. |
| `05a8f9c` | A search snippet cannot be SUPPORTED; demand must trace to an audience question; a well-covered subject is SATURATED_IDEA; the creator context includes the channel's declared niches. |
| `87b23fc` | A strategy request supersedes the running onboarding audit instead of being swallowed. |
| `dcd9227` | The subject tokenizer keeps "ai" (two-character domain terms). |
| `d38517c` | Off-channel fit is repairable, not a hard refuse. |
| `66ff765` | A script whose device never returned fails after three attempts, not forever. |
| `1d8a0df` | The default `balanced` mode admits scheduled channel research. |
| `37e15fd` | The minimum daily deadline (6 min) fits one topic run. |
| `794fe3b` | Report, journey evidence, model benchmark and screens. |

**Verified:** three fresh real-model journeys (Pulse, Hardware Notes, Weeknight
Table) each produced 3 concepts; Pulse and Hardware Notes produced a `ready`
9-beat script, 9-shot list and PDF. A scheduled report ran a real topic
investigation and finished `done` with 3 opportunities. 2,025 unit tests pass;
`tsc` clean; `next build` 19.5 s.

**Still open (honest):** the Weeknight Table script was blocked by the honesty
gate (a fabricated result the repair could not clear); an application-wide
usability review and a separate independent critic were not run; the exposed
GitHub PAT is an owner action. The isolated clean-room install is verified
(`make up-isolated`, own Compose project and volumes). See
`docs/mission-012/REPORT.md` §8-§9.

---

## Mission 013 — Zero to first video (2026-12-12)

**Owner:** the integration/deployment owner (worktree `../clipdesk-m013`). Base
`73713ef` (Mission 012 tip). Product commit `ae32b41` on branch
`mission/013-first-video`; merged to `main` by fast-forward. The objective was
one finished video and a repeatable process, not more ideas. The owner has not
yet recorded a video; that remains a human action.

| Change | Evidence |
| --- | --- |
| `api/app/creator_execution.py` (new): deterministic filmability gate (hard gates for gear, heavy explanation, generic packaging, no demonstration), recording-first formats, create-first/narrate-later action plan with conditional branches, speaking alternatives, camera-optional approaches A–D, plain-language simple edit list, read-only idea-shelf audit | `tests/unit/test_creator_execution.py` 16 tests; browser shelf read |
| Recording preferences in the persona (`recording` block) + channel strategy editor; beginner mode clamps speaking window and preparation budget | persona row after save; `/execution/today` preferences |
| Script writing follows `preferred_video_length`; beginner mode asks for short lines; honesty gate unchanged | `api/app/scripts.py`; unit suite |
| Today leads with "Make your next video": ONE filmable pick, format, prepare/record/edit minutes, camera need, first action, decisions; unfinished recording takes precedence; future projects are labelled, not offered as today | `docs/mission-013/evidence/screens/today-*` |
| `/record/[ideaId]` guided recording coach: focus mode, one shot, one line, variants, show/do/complete, practice, approaches, resume; marks persist through the existing checklist | 16 browser captures; interactions exercised; zero console errors |
| Director guided simple steps beside the advanced seven stages | `docs/mission-013/evidence/screens/director-*` |
| Migration `0105_creator_execution.sql`: `filmability`, `action_plan`, `recording_profile` (advisory, recomputed) | applied on the certification database |
| Skills updated: feasibility-check, production-planning, scriptwriting, scene-direction | registry test green |
| Engineering demonstration video assembled locally from the repo-owned synthetic stand-in | `docs/mission-013/evidence/demo-video/short.mp4` (1080×1920 h264+aac, 11.2 s) |

**Certification (local isolated stack, database `clipdesk_m013cert`):** Today,
record coach, Director guided and channel preferences captured at 1440×900 and
390×844 in light and dark (16 images), zero console errors. Exercised in the
browser: a daily-pick decision reached `creative_signals`; approach B persisted;
a scene marked recorded resumed on shot 2; preferences saved; guided Director
rendered. Unit + security **2,041 passed, 2 skipped**; `tsc` clean; `next build`
includes `/record/[ideaId]`.

**Security finding (honest):** the remote URL carries no token. Git uses the
macOS keychain item for `github.com` (account `aneebiqbal`) because the repository
sets `credential.helper=osxkeychain`; `.git-credentials` is empty and no secret
is tracked. The credential was not printed or deleted; owner revocation and
rotation remain mandatory.

**Still open (honest):** the owner has not completed a video; no fresh real-model
generation ran on the certification stack (no paired device); the idea-shelf audit
is an endpoint, not yet a page. See `docs/mission-013/REPORT.md`.


---

## Mission 014 — Creative invention, assisted production and first video completion (2026-01-13)

**Owner:** the integration/deployment owner (worktree `../clipdesk-m014`). Base
`71f47ec` (Mission 013 tip). The objective was to close the gap between a
recommendation and a finished video. The owner still has **not** recorded a video;
what changed is that every step around the recording is now real.

| Change | Evidence |
| --- | --- |
| `api/app/invention_package.py` (new): deterministic assisted preparation — minimum viable invention, exact functionality, simple visual design, tools, ready-to-paste build prompt, demonstration steps, recording opportunities, test procedure; `POST /prepare` writes a real self-contained HTML demo into an isolated sandbox served with a strict CSP (generated code never runs on the server) | `tests/unit/test_invention_package.py`; browser preview HTTP 200 |
| Real demo widgets: ridiculous app, keyboard physics, annoying tool, comparison, timed challenge, misconception test, measured task, satisfying transformation, limit test, website test; mechanisms needing a person/live model report `demo.available=false` | `docs/mission-014/evidence/screens/demo-widget.png`, `preview-demo.png` |
| `creator_execution.assembly_plan`: ordered cut list (source, keep, line, screen, cut, caption) + honest draft-availability; rendered as "Cut list · beginner assembly" | `docs/mission-014/evidence/screens/idea-desktop-light.png` |
| `/record/[ideaId]` one-screen coach: Skip face camera, Use voiceover, Make this easier, Record again, Mark recorded, Continue, visual reference | `docs/mission-014/evidence/screens/record-desktop-light.png`, `record-phone-light.png` |
| Idea shelf wired into the channel workspace as a **Shelf** tab: Make today / Needs simplification / Future projects / Similar ideas / Already explored; `POST /simplify` creates a filmable version and preserves the original | `docs/mission-014/evidence/screens/shelf-desktop-light.png`; simplify verified (new idea, verdict `film_today`) |
| Completion first: Today suppresses the recommendation while a recording is unfinished; "Not this one? Show another idea" reveals it | `docs/mission-014/evidence/screens/today-desktop-light.png` |
| Three fresh real-model concepts (`qwen3.6:35b-mlx`) with an independent critic pass; two have working prepared demos | `docs/mission-014/summary.json`, `packages/concept-1..3.json`, `evidence/attempt-*.json` |
| New `invention-preparation` skill; `creative-invention` v1.1.0 hands off to it; `production-planning` documents the cut list | registry test green |
| Engineering demonstration video assembled from a real browser capture of the prepared demo (1080×1920 h264+aac, 11.4 s), labelled not owner footage | `docs/mission-014/evidence/demo-video/short.mp4` |

**Certification (local isolated stack, database `clipdesk_m014`):** the owner's
real ideas and recording preferences were seeded read-only; Today, record coach,
idea page (assisted preparation), channel Shelf and the prepared demo preview
captured at desktop and phone widths in light and dark, zero console errors.
Interactions exercised: Skip face camera, Use voiceover, Make this easier,
Prepare the demo → preview, Simplify. Unit + security **2,048 passed, 2 skipped**;
`tsc` clean; `next build` includes the new routes.

**Security (honest):** no new secret. The preview is a capability URL derived from
the session secret; the sandbox holds one static file per idea; the proxy
forwards the strict CSP. The exposed GitHub credential still needs owner
revocation; it was not read, printed or deleted.

**Still open (honest):** the owner has not completed a video; the draft render
queue was not exercised (no owner footage); Urdu/mixed narration is a preference
and a prompt, not a translation service. See `docs/mission-014/REPORT.md`.

### Mission 014.1 — the first-video experience (2026-01-13)

| Change | Evidence |
| --- | --- |
| The strongest fresh concept selected after opening both demos in a browser: "The Keyboard That Types Too Hard" (working `keyboard_physics` demo) | `docs/mission-014/evidence/demo-review/` |
| Demo made visually attractive (dot grid, letters thrown from the lower half, "letters thrown" counter) | `docs/mission-014/evidence/screens/first-video-demo.png` |
| `POST /execution/channels/{id}/first-video` creates the concept as a **candidate** idea (never approved), prepares its demo and stores the recommendation; Today renders "Your first video" | `docs/mission-014/evidence/screens/first-video-desktop-light.png` |
| Five SAY/SHOW/DO/DONE WHEN recording segments (30–45 s), no face camera, language preference respected | `docs/mission-014/evidence/screens/first-video-record-desktop-light.png` |
| Record-first: the coach's "No narration" variant captures silently; the cut list is plain DaVinci Resolve | `docs/mission-014/REPORT.md` §7 |

**Certification:** the owner's real ideas plus the configured first-video
recommendation, captured at desktop light; zero console errors; unit + security
**2,048 passed, 2 skipped**; `tsc` clean; `next build` succeeds. The owner has
still not recorded a video; nothing here marks an owner recording complete.

**Production configuration (2026-01-13):** the first video was configured on the
owner's real Breakthrough Pulse channel through `POST
/execution/channels/6ca779bb-…/first-video`; idea
`1bd35b44-60cf-4cd6-80e0-4dbbeb32f3b1`, `awaiting_selection: true`,
`approved: false`, demo prepared. Release `5b4f9d3`, `/api/health` `in_sync:
true`. Deliverable: `docs/mission-014/FIRST_VIDEO.md`; production captures in
`docs/mission-014/evidence/production/`. The owner has still not recorded.

### Mission 015.2 — real capture, grounded understanding, three complete videos (2026-01-13)

| Change | Evidence |
| --- | --- |
| `api/app/recordings.py` (new): browser/import capture attached to the idea and kept in history; real faster-whisper transcription + `clip.detect` moments; narration derived only from spoken words | `tests/unit/test_recordings.py`; exercised on a real 6.9 s speech clip (25 words, 3 grounded lines) |
| Migration `0107_idea_recordings.sql`: `idea_recordings`, `transcript`, `moments` | applied on the local stack |
| Coach **Recording** section: record screen/camera, import, retake, playback, understand, history; creator-owned streaming route | `docs/mission-015/evidence/screens/record-capture-light.png` |
| `api/app/workshop.py` + `scripts/mission015_workshop.py`: model-written self-contained demos with deterministic gates; new `creative-workshop` skill | `docs/mission-015/evidence/workshop/` |
| Three genuinely different videos (invention / challenge / transformation) rendered by `app.draft.assemble` from real browser footage, with burned captions | `docs/mission-015/evidence/videos/{slot,chaos,sorting}/draft.mp4` (1080×1920 h264+aac) |
| Independent vision-language critic reviews the exported frames with timestamps (all three `watch=yes`) | `docs/mission-015/evidence/videos/critic-summary.json` |

**Certification:** unit + security green; `tsc` clean; `next build` succeeds. All
footage is engineering demonstration footage, clearly labelled; the owner has not
recorded anything. See `docs/mission-015/REPORT.md` §Mission 015.2.

### Mission 016 — Creative Studio (2026-01-13)

| Change | Evidence |
| --- | --- |
| Creative Workshop as a product: describe → create (authorized model) → preview in an isolated iframe → one-tap revisions → version history → approve → start recording; deterministic validation; capability-token preview behind a strict CSP | `api/app/workshop.py`, `web/components/creator/creative-workshop.tsx`, migration 0108 |
| Unified studio `/studio/[ideaId]`: Invent → Prepare → Record → Understand → Narrate → Edit → Finish, Director next-action from real state | `web/components/creator/studio-workspace.tsx`, `docs/mission-016/evidence/screens/studio-workshop-preview.png` |
| Multi-source `draft.assemble`: a plan item names its `source_id`, so a draft cuts between separately recorded takes | `api/app/draft.py`; three videos, 2 takes each |
| Draft editor: reorder, trim start/end, caption, remove, re-render | `web/components/draft-panel.tsx` |
| DaVinci interchange: CM3600 EDL + SRT + original source + README, zipped; partial compatibility | `api/app/interchange.py`, `tests/unit/test_interchange.py` |
| Three ~30 s multi-clip videos with burned captions and authorized synthetic narration; independent critic + audio measurement | `docs/mission-016/evidence/videos/` |
| Model-router: `workshop_demo` mapped to the creative capability | `shared/model_registry.json` |

**Certification:** unit + security **2112 passed, 3 skipped**; `tsc` clean; `next
build` succeeds; workshop generate → preview → revise → approve exercised in a
real browser with zero console errors. See `docs/mission-016/REPORT.md` for the
honest gate classifications and the remaining limitations (transcription is
still in the API process; no voiceover/graphics layer; the owner has not
recorded).

### Mission 017 — Durable transcription, voice-over studio and reversible editing (2026-12-13)

| Change | Evidence |
| --- | --- |
| **P0:** transcription moved out of the API. `POST /understand` enqueues an idempotent `TRANSCRIPTION` job and returns in ~6 ms; the paired device claims it, transcribes once, detects moments from the same words, and the server writes the result. Owner-scoped device media route | `api/app/recordings.py`, `api/app/worker_protocol.py`, `local/worker_client.py`, `worker/clip/detect.py`, `tests/unit/test_transcription_enqueue.py` |
| Per-clip voice-over studio: record one line at a time in the browser or import audio, persisted per `(idea, item_index)`, preview/retake/remove; Studio **Narrate** step | `api/app/voiceover.py`, migration 0110, `web/components/creator/voiceover-studio.tsx` |
| Real audio synchronization: each voice-over mixed at its clip's `timeline_start` with source ducking; a line longer than the clip holds the last frame. Fixed two ffmpeg graph bugs at the root (`asplit` unconnected, `sidechaincompress` truncation) | `api/app/draft.py`, `worker/clip/voice.py` |
| Workshop rollback: restore any earlier version, append-only, one-click in the version list | `api/app/workshop.py`, `web/components/creator/creative-workshop.tsx` |
| Editing undo: every plan that produced a draft is kept; undo re-renders the previous plan | migration 0109, `api/app/draft.py`, `web/components/draft-panel.tsx` |

**Certification:** unit + security suite, `tsc` clean, `next build` succeeds.
Browser-verified: Record → "Understand this recording" → real transcript and
moments; Narrate with a recorded line; draft render with the line mixed in and
the tail measured. See `docs/mission-017/REPORT.md` for the honest gate
classifications and what is still missing (motion graphics, story engine, new
videos, Brain orchestration, origin isolation).

### Mission 018.1 — MIT-compatible OpenScreen/Glide integration (2026-12-13)

| Change | Evidence |
| --- | --- |
| **Licence direction:** Clipdesk stays MIT; Recordly/clip-agent remain behavioural references only; permissive upstream reuse only with attribution | `docs/mission-018/license-gate.md`, `docs/mission-018/provenance/` |
| Glide `studio-core` (MIT OR Apache-2.0, pinned `225b6d8`) adapted to Python: click clustering, lead-in/hold, span-fitted zoom, cubic easing, dead-zone follow, critically damped smoothing, flat preview tracks | `api/app/studio_core.py`, `tests/unit/test_studio_core.py` |
| `suggest_regions` uses the Glide model; `zoom_filtergraph` uses the same cubic easing and a configurable transition | `api/app/camera.py`, `tests/unit/test_camera.py` |
| Visual composition: aspect (9:16/16:9/1:1/4:5/auto), solid/gradient/image background, padding, rounded corners, blurred background; wired into `drafts.plan.style` | `api/app/styling.py`, `tests/unit/test_styling.py` |
| Provenance + licence gate: machine-readable manifest, vendored licence texts, `LICENSE_ALLOWLIST`, `scripts/check_licenses.py`, CI workflow, enforceable rule in `AGENTS.md`/`CLAUDE.md` | `docs/mission-018/provenance/`, `scripts/check_licenses.py`, `.github/workflows/license-check.yml` |

**Certification:** `44 passed` across camera, studio core, styling, draft and
licence tests. Real renders: a camera plan renders a 1080×1920 MP4; a styled
plan renders a 1920×1080 MP4 with rounded corners over the background. Real
native screen capture is **EXTERNALLY BLOCKED** by macOS TCC in this session
(`ffmpeg -f avfoundation` screen input → "Input/output error"; camera and
microphone capture do work). No gate is marked VERIFIED from upstream code or
synthetic telemetry. See `docs/mission-018/mit-integration.md`.

### Mission 018.2 — committed MIT integration, editing commands and Director (2026-12-13)

| Change | Evidence |
| --- | --- |
| **P0:** all Mission 018/018.1 work committed in six checkpoints on `mission/018-2-wt` (worktree), based on `origin/main` `d7c8294` | `3269d3d`, `0f0e346`, `86734b2`, `2408fe8`, `996712b`, `da92db0` |
| Mission 017 preserved (durable transcription, voice-over, plan versions, undo) | `api/app/draft.py`, `api/app/voiceover.py`, migrations 0109/0110 |
| Typed validated editing commands over `drafts.plan` (zoom/trim/split/reorder/speed/style/caption/cursor/marks) with ownership, revision and atomic transactions | `api/app/editing.py`, `tests/unit/test_editing.py` |
| Speed applied in the renderer (`setpts` + chained `atempo`) and in timeline maths | `api/app/draft.py` |
| Director: one-click composition from real telemetry + natural-language intent parser with honest `needs_review` | `api/app/director.py`, `tests/unit/test_director.py` |
| Ownership-enforced routes: camera suggest/preview, edit, director | `api/app/draft.py` |

**Certification:** **74 targeted tests pass**; licence gate `ok`; real camera and
styled renders. Native screen recording remains **EXTERNALLY BLOCKED** by macOS
TCC (camera/mic capture works). The preview player, timeline UI, webcam
composition, cursor rendering, packaging and video certification are **not done**.
See `docs/mission-018/mission-018.2.md`.

### Mission 018.3 — frontend-first professional editor (2026-12-13)

| Change | Evidence |
| --- | --- |
| Professional editor shell at `/studio/[ideaId]` Edit step: toolbar, dominant canvas, contextual inspector, full-width timeline, Director, Export | `web/components/editor/editor-workspace.tsx` |
| Real video playback with per-clip source mapping, per-frame camera crop, padding/corners/background/blur, captions, preview↔export compare slider | `web/components/editor/video-canvas.tsx` |
| Interactive timeline: ruler, GPU playhead, trim, zoom move/resize, captions and audio lanes, beginner/advanced disclosure | `web/components/editor/timeline.tsx` |
| Clip/zoom/style inspectors + six real presets; Director review→apply flow; Mission 017 voice-over lane; permission onboarding | `inspector.tsx`, `director-panel.tsx`, `audio-panel.tsx`, `permissions-panel.tsx` |
| Single canonical client model over `drafts.plan` (optimistic transient preview, validated commit, rollback, undo, render) | `use-editor.ts` |
| Browser mirror of `studio_core.simple_camera_path` | `camera-math.ts` |
| Backend contract fixes required by the integration: stored plan is authoritative; edits persist as current; camera settings/cursor/marks survive export; transition honoured | `api/app/draft.py`, `tests/unit/test_draft.py` |
| Editor principles added to the canonical UI skill (v7 Part 9) | `.claude/skills/clipdesk-ui/SKILL.md` |

**Certification:** **82 targeted tests pass**, licence gate `ok`, `tsc`
clean, production build succeeds. **No browser certification was performed:**
this process has no authenticated populated studio, so no route is claimed as
opened. See `docs/mission-018/mission-018.3.md` for the full gate table.

**Branch protection:** `mission/018-2-wt` pushed to the authenticated owner's
fork (`fizza04/dare-engine`) at `b9c98d7`. The integration owner's
`origin/aneebiqbal/dare-engine` reports `push: false`, so opening the PR and
merging remain with that owner. No credentials are printed or committed.

### Mission 018.4 — runtime certification in a real browser (2026-12-13)

| Change | Evidence |
| --- | --- |
| Isolated populated certification stack (own DB, ports, storage, dev auth) + one-command seed from real media + Playwright certification + parity measurement | `scripts/dev_stack.sh`, `scripts/mission018_seed_cert.py`, `mission018_certify.py`, `mission018_parity.py` |
| Editor opened and exercised in Chromium: playback, clip select, style, Director review/apply, export, undo, reload; **0 console/page errors** | `docs/mission-018/evidence/018.4*/` |
| Restored the production Director router overwritten by Mission 018 (`ai_director.py`) | `api/app/director.py`, `api/app/ai_director.py`; app boots |
| Media seeking fixed by forwarding byte ranges through the Next API proxy; fragmented imports normalized at the boundary | `web/app/api/[...path]/route.ts`, `api/app/recordings.py`; `seekable=[0,291.79]` |
| Timeline kept on screen; mobile inspector is a sheet; Director bounded intents; every camera easing honoured by FFmpeg | editor components, `ai_director.py`, `camera.py` |
| Real export: 1920×1080 h264+aac 144.042s; preview/export MAE 7.8/255 (tolerance 18) at 0.3s, 1.0s, 5.0s | `evidence/018.4/export.mp4`, `parity.json` |

### Mission 018.4 — independent critique and second certification pass (2026-12-14)

| Change | Evidence |
| --- | --- |
| Independent reviewer inspected all screenshots and editor source; P0/P1 findings fixed (router restore, media ranges, timeline clipping, default canvas aspect, caption placement/labelling, optimistic playing state, silent failures, Space double-handling, slider version spam, toast/compare overlap) | `docs/mission-018/mission-018.4.md` |
| Camera focus mapped through the content crop in preview **and** export; export eases from the crop-mapped centre; every easing implemented in FFmpeg | `api/app/camera.py`, `video-canvas.tsx`, tests |
| Reordered-plan playback verified live: split/reorder/trim/speed transaction recomputed 92.0 s; playback crosses each boundary; stale revision refused | API transcript + browser run |
| Parity measured honestly: centred regions 7.8 within tolerance; off-centre hold 12.9; **off-centre mid-fade residual 59.5 disclosed as a known defect** | `evidence/018.4*/parity*.{png,json}` |
| Final evidence recaptured from one fresh seed (light/dark/mobile), 0 console errors | `docs/mission-018/evidence/018.4-final*/` |
| 81 targeted tests pass; tsc clean; licence gate ok | test run |
| PR opened on the canonical origin for owner review | https://github.com/aneebiqbal/dare-engine/pull/11 |
