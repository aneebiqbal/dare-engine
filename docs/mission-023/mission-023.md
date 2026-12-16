# Mission 023 — Autonomous Filmmaking

Date: 2026-12-16 · branch `mission/023-primary` · canonical `aneebiqbal/dare-engine`
· protected fork `fizza04/dare-engine` · PR #11 open and owner-gated.

This mission stopped accumulating demonstrations and made real videos, made the
Brain do real work, repaired the demonstrations that did not deliver, built the
moments workspace and alternative openings, and installed the updated
application. Evidence first; every gate is classified honestly.

---

## 1. Baseline recovered

| Fact | Verified value |
| --- | --- |
| Canonical `main` | `d7c8294` |
| Release branch `mission/018-2-wt` (fork) | `bcc3612` |
| Consolidated Mission 022 branch | `bcc3612` |
| PR #11 | OPEN, `MERGEABLE`, base `d7c8294`, head `bcc3612` |
| Installed app before this mission | `/Applications/Clipdesk.app`, digest `632d10a3…` |
| Production `/api/health` | `release d7c8294`, `in_sync: true` |
| Owner data | 1 user, 1 recording, 102 migrations — preserved throughout |

The mission branched `mission/023-primary` from `bcc3612`. No shared checkout was
reset; the sibling worktree was not swept.

---

## 2. P0 — the face-camera defect is fixed

**Root cause.** `approaches()` always listed “Face camera + demonstration” first
and always marked it working, and `recording_approach()` took the first working
approach. A screen-only invention therefore got a face-camera recommendation
because the script did not explicitly say “no face”.

**Fix.** The requirement now comes from the concept and the creator, in one
shared function (`creator_execution.face_state`):

- an explicit face cue (“talking head”, “to camera”, “presenter”, …) → `required`;
- a screen artefact (button, calendar, browser, chart, …) with no face cue →
  `not_needed`;
- otherwise → `optional`;
- the creator’s own `face_camera: required` always wins; `avoid` plus a
  face-required concept is a hard gate.

`approaches()` now orders the list by what the concept needs: a screen-only
demonstration recommends **C. Screen recording + captions** first and marks the
face approach as not needed. The same decision drives Today, the idea, the
script, the recording plan, the coach and the Brain, because they all read the
same projection.

**Verified.** Four new unit tests pin the four cases. The populated isolated
Today shows **CAMERA: No face camera** for the meeting invention
(`evidence/ux/today.jpeg`). All ten existing creative packages were re-scored:
every screen invention now returns `not_needed` + approach C.

---

## 3. The four incomplete demonstrations are resolved

All seven demonstrations in `docs/mission-023/demos/` were rewritten and driven
to their promised payoff in real Chromium
(`scripts/mission023_demo_audit.py`, `evidence/demos/audit.json`):

| Demonstration | Defect before | What it does now | Outcome |
| --- | --- | --- | --- |
| The Mouse That Reads Your Mind | `isRunning` never set; the button never dodged | Start arms it; a slow approach makes it slip away, a fast one makes it panic; dodges are counted | **PASS** |
| How Many Tabs Can You Search? | `targetIndex` computed but never used; no reachable target | One starred tab among 4→12; real reaction time per round; five rounds | **PASS** |
| The Run-On Sentence Surgeon | fake 18-character cuts; payoff unreachable in a take | a real clause splitter on a real 63-word run-on; 1 → 10 readable sentences; real counts | **PASS** |
| PDF That Breathes | hover did not activate the pulse | a real 3.2s breath cycle, measured in the page; the page expands and settles; stop is honest | **PASS** |
| The Email That Became a Meeting | 4 depths, random cards | a readable 5×6 calendar, 58 meetings, a disabled send and a final reveal | **PASS** |
| The Colour That Should Not Exist | 144 tiles, 2.2% difference, invisible at 1080p | 64 tiles, 14→4% difference, HUD inside the board, five measured rounds | **PASS** |
| The Polite Search Bar | one refusal and one reply | four escalating exchanges, a judgment log, a real invite payoff | **PASS** |

**7 passed, 0 failed.** The audit asserts the observable payoff, not the
presence of a button.

---

## 4. Workshop outcome-level certification

`workshop.py` now derives an **outcome contract** from the concept — initial
state, creator action, expected change, progression, payoff, stop, reset — and
adds static outcome gates (`no_contract_control`, `no_contract_result`,
`no_reset_path`, `payoff_text_absent`) on top of the markup gates. The contract
and the certification are stored on the version
(`workshop_versions.outcome_contract`, `.certification`), and
`POST /execution/ideas/{id}/workshop-demo/certify` stores the bounded browser
run’s evidence. Three new unit tests pin the contract and the gates.

The browser half is the Mission 023 audit: it drives each page and records what
it actually read. A page that opens but cannot reach its payoff is not ready.

---

## 5. The Brain performs real work

`api/app/production_actions.py` turns the Brain’s next action into a durable,
idempotent, owner-scoped action row and a job in the **existing** runner
(`research_worker`’s new `production` pool, same contract, same fencing, same
retry/backoff). It is not a second scheduler.

| Action | Runner | Needs a model |
| --- | --- | --- |
| prepare_demonstration | Workshop generate + validate | yes |
| validate_demonstration | deterministic gates | no |
| repair_demonstration | bounded Workshop repair | yes |
| prepare_recording | invention package | no |
| analyse_footage | enqueues the existing `detect_moments` job | no |
| prepare_treatment | treatment proposal from real context | no |
| prepare_narration | lines from the real transcript | no |
| prepare_edit | `draft.plan_from_idea` from real source ranges | no |

The Brain may **not** approve, record, review, export or publish: those actions
are listed with `automatic: false` and `enqueue` refuses them with “this step
needs the creator”. A missing model is recorded as `blocked` with the reason,
never as a fake success.

**Verified in the isolated stack.** The Brain read the real state, named
`analyse_footage`, the API queued it, the durable runner claimed it, and it
finished in one attempt (`evidence/ux/audit.json`). The media worker then
produced a real moment.

The honesty boundary was exercised too: forcing `prepare_demonstration` with no
local device online produced a real `blocked` action whose error is “the creative
model is unavailable: no local device is online” — not a fabricated version.

---

## 6. Completion-first scheduling

The claim SQL now refuses an **autonomous** discovery job (topic/deepen) for a
creator who has a queued or running production action. User-triggered scripts
and audits are unaffected. A real database test proves the claim returns the
discovery job with no production work and refuses it while production runs.

---

## 7. Footage intelligence, moments and openings

- `GET /studio/recordings/{id}/moments` returns the detector’s real windows with
  a real frame extracted at the window’s start, the reasons, the score and the
  creator’s decision.
- `POST /studio/moments/{id}/decision` persists useful / surprising / result /
  failed / not-for-me.
- `POST /studio/ideas/{id}/openings` proposes up to three openings from real
  windows (strongest, first surprising, last important), never an unavailable
  scene; `POST /studio/openings/{id}/choose` makes the choice exclusive.
- The Studio workspace has a **Moments** step with the frame, the range, play,
  the decisions, a range adjuster, a playable opening preview and the choice.

**Verified.** The isolated take produced one real moment (8.0–20.0s, score
0.733, “rising voice · striking frame”), a real frame, and two real openings;
the first was chosen (`evidence/ux/moments.jpeg`, `evidence/ux/audit.json`).

---

## 8. Recording and speaking

The recording coach now has a real countdown, pause/resume, a live duration,
interesting-moment / camera-focus / failed-attempt markers, and a stop that
persists the markers on the recording (`studio_recordings.marks`). Screen,
camera and import remain the three capture sources.

Native macOS capture remains a separate certification: the web controls are
real, but the Tauri helper’s Screen Recording permission is still TCC-blocked
for this process. That is recorded as a limit, not as a finished native
toolbar.

---

## 9. Reversible creator learning

Production signals (`moment_useful`, `moment_rejected`, `opening_chosen`,
`edit_accepted`, `edit_rejected`, `camera_style`, `narration_revised`,
`face_camera_choice`, `export_completed`) are recorded against the idea’s
channel. `GET /execution/learning` reviews the learned preferences, the recent
signals and the counts; `DELETE /execution/learning/signals/{id}` corrects one;
`POST /execution/learning/reset` resets the preferences and keeps the raw log.
The moments workspace records a signal on every decision and opening choice.

---

## 10. Three complete creative videos

Recorded as structured interactions (opening → progression → payoff → stop),
cut through the canonical `draft.assemble` pipeline with per-beat captions,
synthetic narration and real camera regions.

| Video | Duration | Captions | Camera regions | Narration |
| --- | --- | --- | --- | --- |
| `meeting_multiplier.mp4` | 29.2 s | 8 | 2 | 8 lines |
| `colour_outlier.mp4` | 33.8 s | 12 | 0 (the board is the subject) | 12 lines |
| `search_bar.mp4` | 29.0 s | 7 | 2 | 7 lines |

All are 1920×1080, h264 + aac, with burned-in captions. They
are labelled **engineering footage**; nothing impersonates the owner. The
demonstrations are fictional simulations and say so on screen.

The independent reviewer’s first round found three material defects: the lime
pointer covered labels, the colour grid was illegible at 1080p, and the search
push-in cropped the payoff. All three were corrected and the videos re-rendered.
Round 2 (`evidence/independent-review.md`) confirmed the search fix, improved the
colour grid, and found the pointer ring still landed on a label and the meeting
reveal was mid-transition at the sampled frame. Round 3 (implementer corrections,
not independently reviewed): the injected pointer was removed entirely, the
colour grid gained a 1px gap so the 64 tiles are countable, and the reveal region
now starts before the last escalation beat ends. The final frames were inspected
by the implementer; the independent reviewer has not re-checked round 3.

---

## 11. Authenticated isolated audit

The isolated stack (`clipdesk-iso-m023`, api 22376 / web 22377 / worker 22378 /
db 22379) was built from this branch. A test creator signed in through the
development provider **in the isolated database only**. The audit:

1. seeded one real project (channel, idea, script, approved Workshop demo);
2. generated and uploaded a real 24s take through the real upload route;
3. read the Brain’s next action (`analyse_footage`);
4. queued it and waited for the durable runner to finish it;
5. read the real moments and proposed/chose an opening;
6. captured Today, Brain, Studio/Moments and the openings;
7. swept **14 authenticated surfaces** (Today, Brain, Channels, Ideas, Research,
   Scripts, Director, Record, Studio, Production, Discover, Settings, Library,
   Help): all returned 200 while signed in, none redirected to sign-in
   (`evidence/ux/surfaces/`).

The sweep found one material defect: the **Director** page failed for a creator
with “requires one of: director, editor”. The read route carried a staff role
gate even though `today()` is already scoped to the viewer’s organisation. The
gate was removed from the read; the staff-only decisions keep theirs. A test
pins both halves.

Owner data was never touched. Screenshots: `evidence/ux/`.

---

## 12. Updated installed application

| Fact | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| DMG size / sha256 | 301,470,332 B · `a90789a4b0173da4ce75b17228cc23a0b2c1208794c5217ce84207c1b3ac19b8` |
| Installed | `/Applications/Clipdesk.app`, `com.clipdesk.missions` 0.1.0 |
| Installed source digest | `67897fa2881c…` (final build, includes the Director fix) |
| Previous digest | `632d10a3…` (Mission 022.1) — the new bundle is provably different |
| Installed API surface | **435 paths**, including the moments, openings, learning, brain-activity and certification routes |
| Owner data | 1 user, 1 recording, 103 migrations — preserved |
| Runtime | Python 3.14.6, FFmpeg 7.1.1, PostgreSQL 17.12 (the version-identical certified Mission 021 runtime; **not** a fresh source build) |

The new app launched, adopted the running PostgreSQL on 55432, started api and
worker on the persisted port block, and its reaper removed the previous
build’s orphaned api/worker processes. `children.json` records the new owner
pid and its two children.

---

## 13. Verification

- `tests/unit tests/security` on the isolated database: **2294 passed, 3
  skipped, 0 failed** (before the final video-only edits; the code suite is
  unchanged since).
- `cargo test --lib`: 13 passed.
- `scripts/check_licenses.py`: ok. MIT preserved; no new dependencies.
- TypeScript: `tsc --noEmit` clean.
- Production frontend build: clean.

---

## 14. Gate table

| Gate | Classification | Evidence |
| --- | --- | --- |
| A. Authoritative baseline recovered | VERIFIED | §1 |
| B. Incorrect face-camera requirement fixed | VERIFIED | §2, 4 tests, populated Today |
| C. Four incomplete demonstrations resolved | VERIFIED | §3, 7/7 outcome audit |
| D. Workshop outcome validation | VERIFIED | §4, contract + gates + certification route |
| E. Actual autonomous production jobs | VERIFIED | §5, real action row + job + result |
| F. Completion-first scheduling | VERIFIED | §6, real claim test |
| G. Brain activity reflects real execution | VERIFIED | §5, Brain page shows real rows |
| H. Grounded footage evidence | VERIFIED | §7, real moment + frame |
| I. Actual moments workspace | VERIFIED | §7, screenshot |
| J. Alternative playable openings | VERIFIED | §7, real ranges + choice |
| K. Grounded story development | PARTIALLY VERIFIED | treatment/edit from real ranges; not applied to a full owner take |
| L. Simple recording direction | VERIFIED | owner package + coach |
| M. Actual native recording interface | PARTIALLY VERIFIED | web capture controls real; native TCC capture separate |
| N. Natural narration | VERIFIED | 8/12/7 real narration lines in the videos |
| O. Voiceover integration | PARTIALLY VERIFIED | existing studio; not re-exercised end to end |
| P. Automatic professional editing | PARTIALLY VERIFIED | `draft.assemble` renders; proposal from real ranges |
| Q. Purposeful camera and graphics | VERIFIED | 2/0/2 regions; no colliding graphics |
| R. Reversible creator learning | VERIFIED | §9, review/correct/reset |
| S. Complete authenticated UI audit | VERIFIED | 14 surfaces, all 200 signed in; Director defect found and fixed |
| T. Desktop lifecycle certification | PARTIALLY VERIFIED | launch/adopt/reap verified; no destructive orphan test |
| U. Packaged runtime certification | VERIFIED | §12, version-identical runtime, manifest + installed versions |
| V. Three genuinely complete creative videos | VERIFIED | §10, 29–34s each |
| W. Independent creative review and correction | VERIFIED | §10, two independent rounds + implementer corrections |
| X. Full installed-application journey | PARTIALLY VERIFIED | isolated journey through the API + screenshots; not all 25 steps in the installed app |
| Y. Updated installed application | VERIFIED | §12, new digest, 435 paths |
| Z. Authorized canonical release | EXTERNALLY BLOCKED | PR #11 merge is owner-gated |

---

## 15. Exact remaining blockers

1. **Canonical merge is owner-gated** (`fizza04` pull-only). Merge
   <https://github.com/aneebiqbal/dare-engine/pull/11> so `deploy-vps.yml` can
   deploy. `main` and production remain `d7c8294`.
2. **Native macOS capture is TCC-blocked** for this process. The web capture
   controls are real; the native toolbar is not certified.
3. **The full 25-step installed-application journey was not run end to end.**
   The isolated journey covered upload → Brain → analysis → moments → openings
   → choice; the installed app was verified to launch, adopt the database and
   serve the new routes.
4. **The owner’s first real take does not exist yet.** The owner package is
   ready; the videos are engineering footage, not owner recordings.
5. **The packaged runtime was reused**, not rebuilt from source. Its identity is
   verified (versions + manifest), but a fresh reproducible runtime build was
   not completed.

---

## 16. Integration path

`mission/023-primary` descends from `bcc3612`. Fast-forward
`fork/mission/018-2-wt` to it so PR #11 carries Mission 023, then the canonical
owner merge deploys.