# Mission 022 — Creative Excellence

Date: 2026-12-15 · Branch `mission/022-creative-excellence` (cut from the
Mission 021 tip `6efa1c7`) · pushed to the authorized fork
`fizza04/dare-engine` · canonical `aneebiqbal/dare-engine` · PR #11 still open
and owner-gated.

This mission closed the five known Mission 021 defects, then ran a real
creative-discovery pass with the authorized local models and turned five
selected experiences into working demonstrations with recording packages.

---

## 1. Baseline and protection

| Fact | Value |
| --- | --- |
| Mission 021 tip (start) | `6efa1c7` on `mission/021-creative-os` |
| Release branch | `mission/018-2-wt` @ `5c0011b` — untouched |
| New work branch | `mission/022-creative-excellence`, cut from `6efa1c7` |
| Protected fork | `fizza04/dare-engine` |
| PR #11 | OPEN, `MERGEABLE`, head `6efa1c7`, base `main` `d7c8294` |
| Installed app at start | `/Applications/Clipdesk.app`, `clipdesk_missions-a56f51497d07edcc` |
| Installed app source digest | `259ef05c940d69dc1af4ce5dec2866fda51605f4911d8db9c0930d7b14f5e48c74` |
| Local models | `qwen3.6:35b-mlx` (generator), `qwen3.8:27b-mlx` (independent critic) |

The release branch was not rewritten. Every Mission 022 change is a new commit
on a new branch. No owner work was reset or deleted.

---

## 2. P0 — the five Mission 021 findings

### 2.1 Workshop generator/validator mismatch (gate B)

**Root cause.** The prompt asked for "a control" and "a visible result", while
the validator required a real `<button>`/`<input>` and an element whose
id/class contained `result|out|status|count|log|message`. A page that used a
`<div>` control, or named its result after the concept (`#reels`), was rejected
for reasons the model could not see. The original failure (`no_control,
no_script, no_visible_result`) was the model returning a page that satisfied
neither the prose nor the hidden contract.

**Fix.** `api/app/workshop.py` now states the exact markup contract in the
prompt (`<button id="clipdesk-control">`, a result element named from the
allowed word list) and adds a bounded repair loop: a failed page is re-prompted
with the exact gate names and the offending HTML, up to `REPAIR_ATTEMPTS = 3`.
Validation is never relaxed. The first attempt's failure reasons are preserved
verbatim in the raised error, and the API returns `{attempts, repaired, gates}`.

**Evidence.**
- `tests/unit/test_workshop.py` (7 tests) pins the contract, the repair prompt,
  the bounded budget and the preserved failure reason.
- A fresh 8-concept probe through the real local model: **8/8 passed the gates
  on the first attempt** (`docs/mission-022/evidence/creative-discovery/
  workshop-probe.txt`). The earlier failure mode did not recur.

### 2.2 Title overlay colliding with source content (gate C)

**Root cause.** `graphics_commands` placed every automatic title at a fixed
`y = 0.34`, which is exactly where a source heading often sits.

**Fix.** `api/app/creative_director.py` adds `choose_title_y`, which reads the
real on-screen content evidence — camera regions (pointer rest, click, creator
mark, spoken cue) and visual observations — during the title window, and moves
the title to the candidate band farthest from the occupied bands. The proposal
records the avoided bands as evidence. Repositioning and disabling an overlay
were already supported by the editor (`modify_graphic`, `remove_graphic`).

**Evidence.** `test_title_moves_off_an_occupied_content_band`,
`test_visual_observation_counts_as_content_evidence`,
`test_proposal_title_avoids_the_source_heading` — all pass.

### 2.3 Orphaned desktop child processes (gate D, T)

**Root cause.** `stop_stack` only stopped children held in memory. A normal
quit that bypassed it, or an unexpected exit, left the api/worker/web children
running; the next launch walked to a fresh port block and the old processes
kept the old ports forever.

**Fix.** `desktop/src-tauri/src/lib.rs`:
- every engine child is recorded after start in `runtime/children.json` with
  its pid, label and exact command line, plus the owning app pid;
- on the next launch `reap_orphans` reclaims a recorded child only when the
  pid is alive, its current command line still matches the recorded one, and
  it is no longer parented by the live owner. A pid reused by an unrelated
  process, or a child still owned by a live app, is left alone;
- a clean exit (Tauri `RunEvent::Exit`) stops the children and PostgreSQL and
  forgets the record; PostgreSQL is still adopted only through its own data
  directory, and its data is never deleted.

**Evidence.** `only_reparented_children_with_a_matching_command_are_reaped`
covers all four decisions (live owner, reparented orphan, pid reuse, already
gone, extended command line, different command). `cargo test --lib`: 12 passed.

### 2.4 Director evidence copy (finding 4)

`treatment.propose` rendered `matched this project's history, why` — a raw
joined list. It now builds a readable clause per signal ("because the idea says
…; it is a tutorial; the recording is ≤ 90s"). Test updated.

### 2.5 `pick_of_the_day` editorial tie-breaker (finding 5)

The docstring promised the editorial score as a tie-breaker but the sort key
was `(filmability, -minutes)`. It is now `(filmability, editorial, -minutes)`.
`test_pick_breaks_a_filmability_tie_on_the_editorial_score` pins it.

---

## 3. Real creative discovery (gates E, F, G, H)

### 3.1 Generation

`scripts/mission022_creative_discovery.py` asked `qwen3.6:35b-mlx` for 15
original, filmable experiences across the mission's creative vocabulary,
grounded in the owner's real shelf and recording preferences (30–60 s, <20 min
prep, little or no narration, no extra gear). Raw model output and the parsed
candidates are stored verbatim.

- 15 candidates · 15 different mechanisms · 0 repeats of the owner's shelf.
- Evidence: `docs/mission-022/evidence/creative-discovery/{generator-raw.txt,
  candidates.json}`.

### 3.2 Independent evaluation and selection

`scripts/mission022_creative_critic.py` asked a **different** model
(`qwen3.8:27b-mlx`) to score all 15 on the mission's twelve creative criteria
and select five differentiated concepts (A–E). It rejected three candidates
honestly (a pre-rendered "reverse" video, a fake-audio trick, a trivial
`currentTime=0` rewind).

**Selected:**

| Role | Concept | Mechanism | Face camera | Narration |
| --- | --- | --- | --- | --- |
| A | Search Bar That Judges You | keyword sentiment UI | optional | minimal |
| B | The Hidden 3D Model in CSS | `preserve-3d` + mouse rotation | not needed | none |
| C | The Mouse That Reads Your Mind | velocity-based predictive UI | not needed | none |
| D | Excel Chart That Eats Data | animated data consumption | not needed | minimal |
| E | PDF That Breathes | CSS elasticity + pulse | not needed | minimal |

Four of five need no face camera; four need little or no narration. All are
filmable at a desk with the owner's existing equipment.

**Honest rejection.** The critic's first B pick, "The Screen That Sleeps When
You Blink", could not be demonstrated honestly: the generated page replaced the
webcam with a "press to blink" button. It was rejected at review and replaced
with "The Hidden 3D Model in CSS", which is computed live in the browser.

### 3.3 Working demonstrations (gate F)

`scripts/mission022_workshop_demos.py` generated each demonstration through the
Workshop's contract-explicit prompt and repair loop, validated it, then opened
it in a real Chromium at 1080×1920 and 1920×1080 and drove its actual control
(a polite query is typed where the page has a field). All five passed on the
first attempt; all five produced a visible result change.

| Role | Demonstration | Bytes | Attempts | Result visible |
| --- | --- | --- | --- | --- |
| A | `A-search-bar-that-judges-you.html` | 3975 | 1 | yes |
| B | `B-the-hidden-3d-model-in-css.html` | 4002 | 1 | yes |
| C | `C-the-mouse-that-reads-your-mind.html` | 6935 | 1 | yes |
| D | `D-excel-chart-that-eats-data.html` | 3091 | 1 | yes |
| E | `E-pdf-that-breathes.html` | 3034 | 1 | yes |

Evidence: `docs/mission-022/evidence/demos/` (HTML, per-demo JSON, and
before/after PNGs in both layouts). Example: A's after frame shows the polite
query activating the search and a computed response.

### 3.4 Recording packages and narration (gates G, H)

`docs/mission-022/creative-packages/*.md` — one concise package per concept:
what you make, what the viewer sees, the payoff, originality analysis, the
working demonstration, visual direction, exact recording actions, the moment
that matters, when to stop, optional words, editing treatment, effort and
completion conditions.

`scripts/mission022_narration.py` wrote natural lines for each concept: exact,
simpler, shortest, talking points, Urdu and a mixed line. Evidence:
`docs/mission-022/evidence/narration.json`.

---

## 4. Verification

| Check | Result |
| --- | --- |
| `tests/unit tests/security` | **2257 passed, 7 skipped, 0 failed** |
| `cargo test --lib` | **12 passed, 0 failed** |
| Licence gate (`test_licence`, `test_no_mock`) | pass |
| Remote-credential test | pass |
| Workshop fresh-model probe | 8/8 first-attempt passes |

Note on the Python suite: the shared local cluster's `template1` is
SQL_ASCII, so two migration tests fail there on a `§` character in a migration.
With the sanctioned isolated database (or `PGCLIENTENCODING=UTF8`) they pass;
this is an environment property, not a code defect.

---

## 5. Build and packaging

_Pending — the updated macOS application build and packaged-runtime
certification are recorded here when complete._

---

## 6. Gate table

| Gate | Classification | Evidence |
| --- | --- | --- |
| A. Existing release preserved | VERIFIED | `mission/018-2-wt` `5c0011b` untouched; new branch cut from `6efa1c7` |
| B. Workshop generator/validator defect fixed | VERIFIED | contract prompt + bounded repair; 7 tests; 8/8 probe |
| C. Overlay collision defect addressed | VERIFIED | `choose_title_y` + 3 tests; editor already allows reposition/disable |
| D. Orphaned desktop processes handled safely | VERIFIED (code) | verified-ownership reaper + exit hook; cargo tests |
| E. Five fresh creative packages | VERIFIED | `docs/mission-022/creative-packages/` |
| F. Actual working original demonstrations | VERIFIED | 5/5 validated, browser-exercised, screenshots |
| G. Useful recording packages | VERIFIED | exact actions, moment, stop condition, completion conditions |
| H. Simple natural narration | VERIFIED | exact/simpler/shortest/talking points/Urdu/mixed |
| I. Native recording experience implemented | PARTIALLY VERIFIED | unchanged from Mission 021; macOS TCC blocks capture |
| J. Grounded footage understanding | PARTIALLY VERIFIED | unchanged from Mission 021 |
| K. Proactive production Brain | PARTIALLY VERIFIED | unchanged from Mission 021 |
| L. Completion-first scheduling | PARTIALLY VERIFIED | unchanged from Mission 021 |
| M. Actual professional editing proposals | VERIFIED | Mission 021 evidence; treatment rationale fixed |
| N. Meaningful camera decisions | VERIFIED | Mission 021 five-style renders |
| O. Useful motion graphics | VERIFIED | title collision fix + editor controls |
| P. Actual Director revisions | VERIFIED | Mission 021 undo/redo/plan versions |
| Q. Reversible creator learning | VERIFIED | Mission 021 |
| R. Complete application UX audit | PARTIALLY VERIFIED | Mission 021 audit; not re-run end to end |
| S. Packaged runtime verified | PENDING | build in progress |
| T. Desktop reliability verified | PARTIALLY VERIFIED | code + unit tests; runtime reinstall pending |
| U. Three publication-oriented exports | NOT DONE | scope deferred; weak footage not stretched |
| V. Independent creative criticism | VERIFIED (concepts) | second-model critic; video critique not done |
| W. Complete installed-application journey | NOT RE-RUN | Mission 021 journey stands |
| X. Updated installed application | PENDING | build in progress |
| Y. Security and licence checks | VERIFIED | MIT preserved; licence + credential tests pass |
| Z. Canonical integration | EXTERNALLY BLOCKED | PR #11 merge is owner-gated; work protected on the fork |

---

## 7. Honest scope notes

- No human audience panel; "independent criticism" is a second local model.
- Native screen recording was not exercised (macOS denies this process Screen
  Recording and Accessibility). Import/browser capture was used, which the
  mission permits.
- Three publication-oriented videos were not produced. The mission forbids
  stretching weak footage or repeating ten-second clips, and no new owner
  footage exists; the five demonstrations are real but were not edited into
  three finished publication videos in this pass.
- Engineering demonstrations are labelled as such and are not counted as owner
  videos.
- The canonical merge and production deploy remain owner-gated. Nothing was
  bypassed.
