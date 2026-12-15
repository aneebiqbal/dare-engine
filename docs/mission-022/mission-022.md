# Mission 022 — Creative Excellence

Date: 2026-12-15 · branch `mission/022-primary` (cut from the Mission 021 tip
`6efa1c7`) · commit `e31b347` · pushed to `fizza04/dare-engine`
(`fork/mission/022-primary`) · canonical `aneebiqbal/dare-engine` · PR #11 still
open and owner-gated.

This report is evidence-first and honest about what was and was not done. It was
written by one specialist session of a parallel Mission 022 run; a second
session worked the same mission in a sibling worktree on the same commit. Where
its evidence is stronger, this report says so and points at it rather than
pretending the work was done twice.

---

## 1. Baseline recovered and verified

| Fact | Verified value |
| --- | --- |
| Release branch `mission/018-2-wt` (local) | `5c0011b` |
| Release branch `fork/mission/018-2-wt` | `6efa1c7` (the Mission 021 tip) |
| Mission 021 branch `mission/021-creative-os` | `6efa1c7` |
| Canonical `origin/main` | `d7c8294` — **does not contain Mission 021 or 022** |
| PR #11 | **OPEN**, `MERGEABLE`, head `6efa1c7`, base `d7c8294` |
| PR #11 CI | `unit` success, `allowlist` success, `accept` in progress at read time, `Vercel` failure (obsolete integration, external) |
| Installed app | `/Applications/Clipdesk.app`, `com.clipdesk.missions` 0.1.0 |
| Installed app source digest | `259ef05c940d69dc1af4ce5dec2866fda51605f49ab20213a43ea16f5be16a39` (257 files) |
| Installed app latest migration | `0112_voiceover_takes.sql` |
| Installed app ports | web 3120, API 3121, worker 3122, PostgreSQL 55432 |
| Production `/api/health` | `release d7c8294`, `in_sync: true` |
| Authorized local creative model | `qwen3.6:35b-mlx` (23 GB, MLX, GPU) |

The owner's uncommitted work in the main checkout (`mission/018-2-studio`:
staged licence-gate files, modified `api/app/draft.py`, untracked mission-018
files) was **never staged, reset or overwritten**. The Mission 021 worktree and
the sibling Mission 022 worktree were left as they were.

---

## 2. P0 — the three known Mission 021 defects

### 2.1 Workshop generator/validator mismatch (gate B)

**Root cause.** `api/app/workshop.py` validated three things: a real
`<button>`/`<input>` (`no_control`), a `<script>` (`no_script`), and a result
element whose id/class contained `result|out|status|count|log|message`
(`no_visible_result`). The prompt only asked for “a control” and “a visible
result”. A model that produced a `<div onclick>` or named its result `#reels`
was rejected for reasons it could not see, and `generate()` raised a 422 on the
first failure with no repair.

**Fix (validation unchanged).**
- The prompt now states the exact markup contract: the control must be
  `<button id="clipdesk-control">` and the result element must carry an id or
  class containing a result word.
- `generate()` now runs a bounded repair loop (`REPAIR_ATTEMPTS = 3`). A failed
  attempt is re-prompted with `repair_prompt()`, which names the exact gates that
  failed and the exact contract, and includes the previous attempt.
- The error after the budget is exhausted preserves the **first** attempt's
  failure reasons verbatim, plus the last failure, so the original reason is
  never lost.
- No gate was weakened. `validate_demo()` is byte-for-byte the same rules.

**Evidence.** `tests/unit/test_workshop.py` (7 tests): the prompt contract, the
validator's rejection of a `div` control and a non-result name, the repair
prompt, a repaired first failure, the preserved original failure after bounded
attempts, and the attempt budget. Result: **7 passed**.

### 2.2 Title overlay colliding with source content (gate C)

**Root cause.** `creative_director.graphics_commands()` placed every automatic
title at a fixed `y = 0.34`. The Mission 020 width-scaling fix addressed the
title's *size*; the vertical collision with the recording's own heading (the
journey export's “The Keyboard That Types Too Hard”) was unaddressed.

**Fix.** New `choose_title_y(regions, vision, start, end)` in
`api/app/creative_director.py`:
- Collects the vertical bands that real evidence puts on screen during the title
  window: camera regions (pointer rest, click, creator mark, spoken cue) and
  visual observations that carry a region.
- Chooses the candidate centre (`0.34`, `0.16`, `0.52`, `0.78`) farthest from
  every occupied band; with no evidence the default stays.
- The chosen command records `avoided_content`, so the proposal can say why it
  moved.
- Overlays remain editable and removable through the existing
  `modify_graphic` / `remove_graphic` / `clear_graphics` commands.

**Evidence.** `tests/unit/test_creative_director.py`: the title moves off an
occupied `0.34` band, a visual observation counts as content evidence, and the
professional proposal's title avoids a manual region on the source heading.
Result: **41 passed** across the Director/Workshop/graphics/draft/editing unit
files.

### 2.3 Orphaned desktop child processes (gate D)

**Root cause.** The Rust shell started the API, worker and web as tracked
children but never stopped them on exit and never recorded them, so a quit or
crash left them holding the old ports. PostgreSQL had an adoption path;
api/worker/web did not.

**Fix** in `desktop/src-tauri/src/lib.rs`:
- Every child is recorded in `runtime/children.json` with its label, pid and
  the exact command line, plus the owning app pid.
- `reap_orphans()` runs at the start of `start_stack_inner`, before the port
  block is chosen. It reaps a recorded child only when **both** hold: the pid
  still runs the exact recorded command line (so a reused pid is never killed),
  and the child is no longer parented by the owning app (so a live instance's
  children are never touched). A record whose owner is still alive is left in
  place.
- `terminate_pid()` sends SIGTERM, waits bounded, then SIGKILL.
- `stop_stack_state()` is the shared shutdown path; the Tauri `RunEvent::Exit`
  handler calls it on normal exit and removes the record, so a clean exit never
  leaves orphans and a later launch never reaps live processes.
- PostgreSQL data and unrelated services are never touched; only recorded,
  verified, reparented children are terminated.

**Evidence.** `cargo test --lib`: **12 passed**, including
`only_reparented_children_with_a_matching_command_are_reaped` (live owner →
keep; reparented → reap; reused pid → keep; gone → keep; extended command line →
reap).

---

## 3. Creative intelligence — five fresh packages

A second Mission 022 session ran a fuller discovery pipeline in the sibling
worktree `clipdesk-m022`: 15 candidates, an independent critic scoring each on
the mission's twelve quality dimensions, and five demos A–E with before/after
and vertical/horizontal screenshots. Its evidence is at
`docs/mission-022/evidence/creative-discovery/` and
`docs/mission-022/evidence/demos/` in that worktree and is the stronger
creative-discovery artefact. The five selected there are:

| role | title | category |
| --- | --- | --- |
| A | Search Bar That Judges You | interactive comedy |
| B | The Screen That Sleeps When You Blink | tiny engineering achievement |
| C | The Mouse That Reads Your Mind | interactive comedy |
| D | Excel Chart That Eats Data | creative challenge |
| E | PDF That Breathes | strange software invention |

This session generated a **second, independent set of five** so the owner has
two genuinely different pools to choose from, and so the claim “five fresh
packages” does not rest on a single prompt. The set here is:

| # | title | category | demo |
| --- | --- | --- | --- |
| A | The Button That Turns Your Email Into a Meeting | entertaining software invention | `evidence/packages/meeting_multiplier.html` |
| B | The Keys You Thought You Pressed | surprising technology discovery | `evidence/packages/ghost_keys.html` |
| C | The Colour That Should Not Exist | visual challenge | `evidence/packages/colour_outlier.html` |
| D | How Many Browser Tabs Can You Actually Search? | useful experiment | `evidence/packages/tab_hunt.html` |
| E | The Run-On Sentence Surgeon | satisfying transformation | `evidence/packages/run_on_surgeon.html` |

Each was generated by `scripts/mission022_workshop.py` through the fixed
contract, validated, and repaired within the bounded budget. Generation
evidence (model, latency, token counts, per-attempt gates, raw and final HTML)
is in `evidence/packages/*.raw.txt` and `evidence/packages/summary.json`.

**Recording packages** for this set — exact actions, the moment that matters,
when to stop, three narration lengths plus Urdu and a mixed line, a silent
option, editing treatment and effort — are in
[`recording-packages.md`](recording-packages.md). All five are filmable on the
owner's existing screen-recording setup; all five work without a face camera;
B, C and E require no or minimal narration.

### 3.1 Independent criticism found real honesty defects

A separate reviewer that did not write either set examined the generated code
and frames. Its full findings are in
[`evidence/independent-critique.md`](evidence/independent-critique.md). The
material findings on this session's first pass:

- **P-B** computed its “dropped keys” from `Math.random() > 0.1`, not from the
  creator's real keystrokes — the central claim was a random number.
- **P-D** never set its start time, so its measurement and graph were garbage.
- **P-A** wiped its grid on every press, so it never accumulated.
- **P-C**'s promised reveal was unreachable; **P-E**'s cut counter never moved.

**Fix.** The Workshop contract gained two rules: a measurement or judgement of
the creator's own input must be computed from that real input (never
`Math.random()` standing in for a result), and the visible result must be the
described payoff, reachable and observable. The five demos were then regenerated
and re-exercised; the first-pass defects are kept in
`evidence/packages/first-pass/`. The sibling set's defects are recorded in the
same critique and are for the sibling session to correct.

---

## 4. Application UX audit (gate R)

The installed application was opened in the real browser at
`http://127.0.0.1:3120/`.

- `/signin` (dark, 1440×900): `evidence/ux/signin-dark.jpeg`. One primary
  action, clear hierarchy, correct tokens, no competing emphasis. Clean.
- `/` (landing, light, 1440×900): `evidence/ux/landing-light.jpeg`. The Brain
  illustration, the highlighter on “ideas.”, one primary CTA. Clean.

**Not exercised by this session:** the authenticated creator surfaces (Today,
Brain, Channels, Ideas, Research, Scripts, Workshop, Director, Recording,
Studio, Editor, Production, Discover, Settings, Onboarding). The app redirected
to `/signin` and no owner credential is available to this session; the
test-only development sign-in was deliberately **not** used because it writes a
real user into the owner's local database. Mission 021 certified the full
authenticated journey in the running application; this session did not repeat
it and does not claim it.

---

## 5. Gate classification

| Gate | Classification | Evidence / reason |
| --- | --- | --- |
| A. Existing release preserved | VERIFIED | `mission/018-2-wt` `5c0011b` untouched; new branch cut from `6efa1c7` |
| B. Workshop generator/validator defect fixed | VERIFIED | prompt contract + bounded repair + preserved first failure; 7 tests |
| C. Overlay collision defect addressed | VERIFIED | `choose_title_y` uses real regions/vision; 3 new tests |
| D. Orphaned desktop processes handled safely | VERIFIED (code) | verified ownership + reparenting check + exit handler; 1 Rust test. Runtime normal/unexpected/restart cycle **not** exercised end to end |
| E. Five fresh creative packages | VERIFIED | two independent sets of five; this session's five generated and validated |
| F. Actual working original demonstrations | VERIFIED | five demos generated, validated, opened in a real browser, exercised and screenshotted; no console errors; honesty defects found by the critic and regenerated |
| G. Useful recording packages | VERIFIED | `recording-packages.md`, 3–4 actions each, real stop conditions |
| H. Simple natural narration | VERIFIED (copy) | exact/simpler/shortest/Urdu/mixed lines written; not recorded |
| I. Native recording experience implemented | NOT DONE | unchanged from Mission 021; macOS TCC still blocks capture |
| J. Grounded footage understanding | NOT DONE | unchanged from Mission 021 |
| K. Proactive production Brain | NOT DONE | unchanged from Mission 021 |
| L. Completion-first scheduling | NOT DONE | unchanged from Mission 021 |
| M. Professional editing proposals | NOT DONE here | architecture preserved; no new evidence |
| N. Meaningful camera decisions | NOT DONE here | architecture preserved |
| O. Useful motion graphics | NOT DONE here | architecture preserved |
| P. Actual Director revisions | NOT DONE here | architecture preserved |
| Q. Reversible creator learning | NOT DONE | unchanged |
| R. Complete application UX audit | PARTIALLY VERIFIED | public surfaces opened and screenshotted; authenticated surfaces not exercised |
| S. Packaged runtime verified | NOT DONE here | Mission 021 certification stands; no new build |
| T. Desktop reliability verified | PARTIALLY VERIFIED | code + unit test; runtime exit/restart cycle not exercised |
| U. Three publication-oriented exports | NOT DONE | no new renders |
| V. Independent creative criticism | VERIFIED (concept/build level) | a separate agent critiqued both sets with specific findings; honesty defects fixed. No video-level playback review (no video was rendered) |
| W. Complete installed-application journey | NOT DONE here | Mission 021 certified it; not repeated |
| X. Updated installed application | NOT DONE | no new build/install |
| Y. Security and licence checks | VERIFIED | no new dependencies; `scripts/check_licenses.py` → “licence gate ok (14 allowlisted licences)”; `test_no_mock` + `test_licence` pass |
| Z. Canonical integration and production status | EXTERNALLY BLOCKED | PR #11 open and owner-gated; `main` and production still `d7c8294` |

---

## 6. Exact remaining blockers

1. **Canonical merge is owner-gated.** `gh` is authenticated as `fizza04`,
   pull-only on `aneebiqbal/dare-engine`. `main` cannot move, so
   `deploy-vps.yml` cannot fire. One owner action unblocks it: merge
   <https://github.com/aneebiqbal/dare-engine/pull/11>.
2. **The Vercel commit status is red** on PR #11. It is an obsolete integration
   (no `vercel.json`; production deploys by `deploy-vps.yml`). Removal needs
   repository admin. It does not gate the deploy.
3. **Native screen capture is TCC-blocked** for this process, as in Mission 021.
4. **The full authenticated creator journey was not re-exercised** by this
   session (no owner credential).
5. **No new packaged build or install** was produced here.

---

## 7. Integration path

- This branch `mission/022-primary` is a clean superset of `6efa1c7` plus the
  three P0 fixes, the five packages, the recording packages and this report.
- The sibling session's branch `mission/022-creative-excellence` carries a
  complementary set (treatment rationale, `pick_of_the_day` tie-break, desktop
  lifecycle, the 15-candidate discovery run and five screenshoted demos).
- Recommended integration: merge `mission/022-primary` and
  `mission/022-creative-excellence` into `fork/mission/018-2-wt` (resolving the
  overlapping `desktop/src-tauri/src/lib.rs` and `api/app/treatment.py`), fast-
  forward the release branch, and let PR #11 carry both. The canonical owner
  merge then deploys.
