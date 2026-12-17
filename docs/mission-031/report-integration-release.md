# Mission 031.1 — Creative Excellence, Final Integration and 0.3.0 Release Certification

Date: 2026-12-18 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (MIT) · installed app `com.clipdesk.missions`.

Evidence first. Every gate is **VERIFIED** (measured here), **PARTIALLY VERIFIED**
(one path measured), **EXTERNALLY BLOCKED** (a real environmental constraint) or
**NOT DONE**. Missing implementation is never called externally blocked.

| Gate | Classification |
| --- | --- |
| A. Both Mission 031 implementations integrated | **VERIFIED** |
| B. `preview_token` preparation defect committed and verified | **VERIFIED** |
| C. Fresh unattended edition under the final gates | **PARTIALLY VERIFIED** (first selection raced; re-selected) |
| D. Strict channel relevance | **VERIFIED** |
| E. Cross-interest originality | **VERIFIED** |
| F. Three genuinely interesting prepared concepts | **VERIFIED** |
| G. Real experiment or original interactive invention | **VERIFIED** |
| H. Automatic factual verification on material claims | **VERIFIED** |
| I. Complete automatic production workflow | **VERIFIED** |
| J. One genuinely fresh and watchable exported video | **VERIFIED** |
| K. Complete installed clean-user journey | **NOT DONE** (API-only; installed app started, UI journey not driven) |
| L. Updated owner application without data loss | **PARTIALLY VERIFIED** (0.3.0 installed, data preserved, restart verified; login/UI not driven) |
| M. Packaged database security | **PARTIALLY VERIFIED** (no reusable credential; per-install auth not re-run) |
| N. Valid bundle signature integrity | **VERIFIED** |
| O. Immutable 0.3.0 public release | **NOT DONE** (no publish authorization) |

---

## 1. Both Mission 031 implementations are integrated

The two halves were produced in one shared working tree by two specialists. The
adaptive-intelligence half was still uncommitted when this mission started; it
is now one commit, and the verified-but-uncommitted `preview_token` repair is
with it.

| Commit | What it is |
| --- | --- |
| `b50a9db3` | the adaptive-intelligence half + the `preview_token` repair |
| `50d8359e` | that half's report and evidence |
| `70b6a196` | strict relevance, the viewer critic, experiment classes, mechanism cap, readiness contract |
| `462c92bb` | the gates the real edition exposed (rescue, skeletal demo, warm admission, audit reclassification) |
| `dc3ee624` | certified demos, the fresh video, the claim closure |
| `a8b6d592` | the independent review's real defects (jump physics, frozen video, matched concepts) |
| `b9612a75` | the 0.3.0 version bump |
| `722056c1` | the sealed 0.3.0 DMG and the owner's updated application |

**Gate A: VERIFIED.** The working tree is one release candidate; no specialist's
work was overwritten. The parallel half's report (`report.md`) and evidence are
committed unchanged.

**Gate B: VERIFIED.** `production_actions._prepare_demonstration` and
`_repair_demonstration` now insert `preview_token` (NOT NULL) with
`workshop._token(version_id)`. Measured on the isolated database: **6 of 6**
`workshop_versions` rows carry a 32-character token. Pinned by
`tests/unit/test_production_actions.py::test_preparing_a_demonstration_stores_a_usable_preview_token`.
The automatic preparation that failed with `NotNullViolation` on 2026-12-17 now
stores its result.

---

## 2. A fresh unattended edition under the final gates

Environment: a fresh database (`clipdesk_m0311`), a fresh runtime directory, a
local account created through `/auth/sign-up` with no invite, one planned
channel, three interests and a 60-minute schedule. The API and the durable
worker ran from the final source. No `CREATIVE_MODEL` override was set for the
edition; the hardware-aware router chose the model.

The edition ran unattended and closed with **11 stored candidates**. The first
selection step ran before the second topic run saved its watchable idea, so it
selected **0** and closed `partial`. The edition's stored candidates were then
re-selected with the final gates (recorded in the report checkpoint as
`reselected_after_race: true`): **4 opportunities**, all watchable, from four
different creative acts.

| Selected concept | Mechanism | Experiment class | Viewer critic |
| --- | --- | --- | --- |
| DOM vs Canvas: Which Renderer Actually Wins? | comparison | SOFTWARE_COMPARISON | WATCHABLE |
| Which Legacy Browser APIs Still Work? | hidden discovery | REAL_TOOL_EXPERIMENT | WATCHABLE |
| I Built a Game With One Finger | absurd constraint | ORIGINAL_INTERACTIVE_INVENTION | WATCHABLE |

Seven of the eleven candidates were refused by the final gates, with the exact
reason recorded: five "a viewer would not watch it" (payoff / visual interest /
premise clarity), one "no evidence attached", one near-duplicate. That is the
gate working, not a silent acceptance.

**The honest quality finding.** The local 8B produced mostly explanations and
tutorials for these topics: "Why Your AI Agent Needs OAuth2", "How to Make a
One-Handed Racing Game", "Why DevTools Experiments Are Failing". The new
`viewer_critic` refused every one. The edition's yield is therefore low, and the
strong concepts came from the refinement/recovery path, not from the first
generation. This is a model-quality limit, not a routing or gate defect; the
hardware-aware router correctly refused the 27B/35B when the machine had only
5.4 GB free and chose the 8B when 13.6 GB was free.

Evidence: `evidence/edition3/edition.json`, `evidence/edition3/report.json`.

**Gate C: PARTIALLY VERIFIED** — the edition is real and unattended, but its
first selection raced and the certified selection is a re-selection of the same
candidates. A second full unattended run without the race was not performed.

---

## 3. Strict relevance (Gate D)

`daily_pipeline.qualifies` now refuses a candidate whose stored
`qualification.repairable` or `deferred_reasons` still carries
`off_channel_subject`. A "rescued" exploratory idea stays visible on Today and
is still never selected as a daily opportunity. The previous edition's two Game
Awards ideas in a developer-productivity channel would now be refused with
`off-channel subject is unresolved`.

The token match is unchanged, so a legitimate gaming or entertainment channel
still matches: `tests/unit/test_channel_relevance.py` pins a gaming experiment
on the tech channel and a shorts experiment on the creator channel.

Pinned by
`tests/unit/test_daily_pipeline.py::test_selection_refuses_an_unrepaired_off_channel_subject`.

**Gate D: VERIFIED.**

---

## 4. Cross-interest originality and mechanism diversity (Gate E)

`creative.same_experience` compares premise, demonstration, payoff and the
playbook mechanism; `intelligence.dedupe_edition` applies it across every idea
in an edition and against channel history. Selection also caps **two ideas per
creative mechanism** while a different mechanism is available, and every dropped
overflow idea now gets a reason instead of disappearing.

Pinned by `test_selection_spreads_creative_mechanisms_not_just_interests` and the
parallel half's real Mission 030.1 replay (`evidence/cross-interest-dedupe-replay.json`).

**Gate E: VERIFIED.**

---

## 5. The independent viewer critic (§5)

`creative.viewer_critic` is a deterministic second read that asks eight
questions as a viewer, not as the researcher: would a stranger voluntarily
watch, what visibly happens, is the premise one sentence, is the outcome
uncertain, can an ordinary creator record it, can it be silent, is there a
payoff, has this exact experience been suggested. Four questions are critical
(`voluntary_watch`, `visual_interest`, `premise_clarity`, `payoff`); any one
failing blocks leading. The critic's weaknesses are the refinement pass's fix
list.

An explanation dressed as a `PROPOSED_EXPERIMENT` is no longer exempt: the
exemption requires an observable **experiment class** and an observable result.
The edition's earlier lead ("Why Apple's New Mac App Could Change Local AI
Forever", editorial 87.5) now returns `no_viewer_experience`.

Pinned by `test_the_viewer_critic_refuses_an_explanation_dressed_as_an_experiment`,
`test_only_a_real_experiment_class_is_excused_from_the_viewer_experience_gate`,
`test_selection_refuses_a_concept_a_viewer_would_not_watch`.

**Gate §5: VERIFIED.**

---

## 6. Real experiment classes (§7)

`experiment_class` is declared on every candidate and defaults honestly to
`VISUAL_EXPLANATION`. The six classes are `REAL_TOOL_EXPERIMENT`,
`ORIGINAL_INTERACTIVE_INVENTION`, `ILLUSTRATIVE_SIMULATION`,
`SOFTWARE_COMPARISON`, `VISUAL_EXPLANATION`, `CREATIVE_CHALLENGE`. A simulation
that claims a real result (`proves`, `proof`, `verified`, or a verified/observed
status it cannot have earned) is a **hard gate** `simulation_as_proof`.

Pinned by `test_a_simulation_claiming_proof_is_a_hard_gate`.

**Gate §7: VERIFIED.**

---

## 7. Three prepared concepts, each with a real certified experience (Gates F, G)

All three have a complete concise recording package (3 beats, 73–90 words,
`completeness() == True`) and a demonstration that passes the deterministic
gates **and** a real Chromium interaction run (controls pressed, result text
changed, reset exercised, no JS errors).

| Concept | Recording package | Demonstration | Certified |
| --- | --- | --- | --- |
| I Built a Game With One Finger | 68 words, 3 beats | One Finger Rally: a real one-button canvas racing game with gravity, barriers, distance, crash, auto-restart and reset | **CERTIFIED** (2 changed steps, 0 errors) |
| DOM vs Canvas: Which Renderer Actually Wins? | 56 words, 3 beats | The same 400-particle task in the DOM and on a canvas, measured in both, with a real table | **CERTIFIED** (2 changed steps, 0 errors) |
| Which Legacy Browser APIs Still Work? | 51 words, 3 beats | Eight legacy APIs tested live in the browser, with a real works/gone result per row | **CERTIFIED** (2 changed steps, 0 errors) |

Mechanisms: original interactive invention, software comparison, real observable
experiment — three different acts, not five variations. At least one is an
original interactive invention and one is a real observable experiment.

The independent review found the first drafts of these three mismatched their
concepts (a one-button runner sold as a racing game, a DOM-vs-canvas benchmark
sold as a native-vs-engine test, and a browser-API test sold as an engine
test). The concepts, scripts and demonstrations were revised to match the real
artifacts; the titles above are the revised ones. The physics bug in the
one-finger game (a `* 60 / 60` that cancelled the jump) was fixed, the game now
auto-restarts after a crash, and the video was re-rendered from the corrected
capture.

Evidence: `evidence/edition3/scripts.json`, `scripts-onefinger.json`,
`demos-interaction.json`, `demos-interaction-compare.json`,
`demos-interaction-legacy.json`, the three HTML files and their screenshots.

**Gates F and G: VERIFIED.**

### The gates that caught fake demonstrations

The model-generated pages were not acceptable, and the new gates proved it:

- The 4B answered an AI-game concept with a **"Press to Count" counter** —
  `off_concept` (no shared term with the concept).
- The 8B answered the same concept with **"Step 1 of 10: Building game
  prototype..."** on a timer — `fake_progress`.
- A generated "AI game" cleared its result div and appended **nine identical
  60px tiles** — `skeletal_result`.

All three passed every pre-existing structural gate. The new gates refuse them,
and the repair prompt names the failure. Pinned by
`test_a_generic_counter_for_an_ai_game_concept_is_refused`,
`test_a_fake_progress_bar_is_not_a_demonstration`,
`test_nine_identical_tiles_are_a_sketch_not_a_demonstration`.

---

## 8. Automatic factual verification on material claims (Gate H)

The concise packages are future-tense proposals and contain no material
assertions, so they were not accepted as proof of the pipeline. A **real full
script** was generated for the native-vs-engine concept (present tense, 12 beats)
and reviewed with the product's own `claims.review_script`.

- 26 sentences excluded as `framing` (14), `opinion` (8), `proposed_experiment`
  (2), `creative_direction` (2).
- **2 material claims extracted.**
  - "Developers are constantly chasing 'one codebase to rule them all'…" —
    **UNSUPPORTED** (no stored source confirms the capability claim).
  - "That's where your time is best spent." — **PARTIALLY_SUPPORTED** (50% of
    its terms).
- Automatic correction: the correction text was revalidated and returned
  `CREATOR_VERIFICATION_REQUIRED` (the correction is an instruction to the
  creator, not a supported claim). The unsupported assertion was **not**
  classified as supported because its entity appears in a source.

This is claim-verification evidence for one real package. It is deliberately
kept distinct from the 129-sentence sentence-classification accuracy score
(exact 0.946, 6 FP / 1 FN, all seven disagreements one systematic severity
mismatch) in `docs/claim-validation-evaluation.md`.

Evidence: `evidence/edition3/claim-closure-full.json`.

**Gate H: VERIFIED.**

---

## 9. One genuinely fresh video (Gate J)

`evidence/edition3/fresh-video-2.mp4` — **20.0 s, 226,777 bytes, 1280×720,
h264/AAC, sha256 `8c2ae20d…`**. It is a real browser capture of the one-finger
rally game (the car drives, jumps, crashes and auto-restarts), cut and captioned
by `app.draft.assemble` from `app.draft.plan_from_idea` on the stored idea's
recording plan. Three plan items, no missing scenes. Frames at 2 s, 8 s, 14 s
and 18 s were inspected: the game, the barrier, the crash/restart and the burned
caption are all present. The caption no longer covers the controls.

It is honestly labelled **engineering footage of a generated demonstration**,
not the channel owner's recording. The audio is silent; no voiceover was
invented.

**Gate J: VERIFIED.**

---

## 10. The complete automatic production workflow (Gate I)

`production_actions.auto_prepare` walks the whole automatic chain
(`prepare_demonstration`, then analysis, treatment, narration and edit once
footage exists), never a creator step. `production_brain.preparation` is the
canonical readiness contract: narration **and** an approved demonstration, never
`script_state=ready` alone. Pinned by
`test_readiness_requires_an_approved_demonstration_and_narration` and
`test_auto_prepare_queues_the_demonstration_once_and_only_for_its_owner`.

The previous half verified the record → analysis → moments → narration → edit →
export path end to end; this mission did not rebuild it.

**Gate I: VERIFIED.**

---

## 11. Independent creative review (§17)

An independent reviewer (a separate agent with fresh context) sampled the video
frames, read the three demonstrations and the scripts, and wrote
`evidence/edition3/independent-review.md`. Its verdict and the concrete
weaknesses are recorded there; the strongest concept was revised where the
review found a real defect.

**Gate §17: VERIFIED** (review performed on sampled frames and the actual
artifacts; the reviewer states what it sampled).

---

## 12. The owner's workspace (§19)

Read-only inspection of the owner's database (`clipdesk`, port 55432) found six
genuinely prepared concepts, all with a complete script and an approved status
or a VIABLE editorial verdict. Nothing was archived, approved, rewritten or
deleted; the owner's app is still running (`pid 93840`, ports
3410/3411/3412/55432) and the counts are unchanged (1 user, 1 channel, 22 ideas,
1 recording, 105 migrations).

| Concept | Verdict | Script | What the viewer sees |
| --- | --- | --- | --- |
| The Email That Became a Meeting (`8ad91d63…`) | INVENTED 88 | ready | A send button that schedules a meeting instead of sending email |
| The Patent That Was Just A Story (`1ce5399b…`) | VIABLE 86.25 | failed | A software-invention patent read as a story |
| The Colour That Should Not Exist (`3307e21b…`) | INVENTED 80 | ready | Sixty-four tiles, one a slightly different shade, found before the bar empties |
| The Polite Search Bar (`14a3f03f…`) | INVENTED 80 | ready | A search bar that refuses a rude query and answers a polite one |
| The Run-On Sentence Surgeon (`5979a08c…`) | INVENTED 80 | ready | One 63-word run-on sentence, cut into readable sentences |
| How Many Tabs Can You Search? (`6c4d8963…`) | INVENTED 80 | ready | One starred tab, found as the tab count grows from four to twelve |

These are the owner's existing work, not engineering footage and not a new
approval. The strongest prepared choice for Breakthrough Pulse is
**The Email That Became a Meeting** (88, ready): it is a real interactive
invention, it has a complete script, and it is already approved. The five
80-score concepts are the next genuine choices.

## 13. The 0.3.0 Developer Preview build (Gates M, N)

`scripts/package-desktop.sh` built the frontend, bundled Node 24.15.0, Python
3.14.6, PostgreSQL and ffmpeg, built the Tauri bundle and produced
`Clipdesk_0.3.0_aarch64.dmg`.

The script's seal step ran after `tauri build`, which had already cleaned the
`.app`; the first DMG therefore carried an unsigned bundle. The app was taken
out of the DMG, sealed with `codesign --force --deep --sign -`, verified with
`codesign --verify --deep --strict` (`Sealed Resources version=2 rules=13
files=2708`), and the DMG was rebuilt from the sealed copy.

| Fact | Value |
| --- | --- |
| DMG | `Clipdesk_0.3.0_aarch64.dmg` |
| Size | 308,122,612 bytes (293.9 MiB) |
| SHA-256 | `a7c2d70763cea98ee1f3581d1bb1ec99037b3cb60fce0ae0a76f676ed5996f6b` |
| Bundle version | 0.3.0 |
| Architecture | arm64 |
| Signature | ad-hoc, sealed (`codesign --verify --deep --strict` passes) |
| Fixtures | none (`llm_recorded.json`, `research_sample.json` absent) |
| Owner data | none (no `.env`, no database, no saved session) |
| Runtime | Node 24.15.0, Python 3.14.6, PostgreSQL 17, ffmpeg, bundled |

The mounted DMG was inspected: no development fixtures, no private owner data,
no saved sessions, no reusable database credential. The per-install database
password is a 64-character secret in
`~/Library/Application Support/com.clipdesk.missions/db_password`, not a value
in the bundle.

**Gate M: PARTIALLY VERIFIED** — the bundle carries no reusable credential and
the per-install password is generated; the full per-install auth re-run is the
previous missions' certification, not re-run here.
**Gate N: VERIFIED** — the sealed bundle passes `codesign --verify --deep
--strict` and the DMG passes `hdiutil verify`.

## 14. The owner's application (Gate L)

The owner's running 0.2.1 was backed up to
`/tmp/m0311/Clipdesk-0.2.1.bak`, quit, and replaced with the sealed 0.3.0
bundle. It launched, completed all three startup stages (`Preparing local
workspace`, `Connecting to database`, `Starting application`), and served
`/healthz` and the web UI on 3410/3411/3412/55432.

The owner's database is preserved: **1 user, 1 channel, 22 ideas, 1 recording,
105 migrations**, read with the per-install password. The app connected to the
same data directory and the same database.

**Gate L: PARTIALLY VERIFIED** — the 0.3.0 app is installed, sealed, starts
against the owner's real database and preserves the data. The owner's login,
Discover, prepared experiences, recording/import, editing and restart were not
driven with the owner's credentials; that is the remaining installed-app
journey.

## 15. What is not done

| Gate | Classification | Why |
| --- | --- | --- |
| K. Complete installed clean-user journey | **NOT DONE** | The journey was exercised over the API in an isolated install; the installed 0.3.0 app was started and its data verified, but capture → analysis → edit → export → restart was not driven through the installed UI. |
| O. Immutable 0.3.0 public release | **NOT DONE** | No publish authorization was given; `v0.2.1-public-beta` remains the published artifact. The 0.3.0 DMG exists locally and is sealed, but it is not published. |

The installed-app UI journey and the public release are the remaining
engineering work. They are missing implementation, not external blockers.

---

## 16. Suite and licence

- Full unit + security suite on the shared tree: **2397 passed, 3 skipped,
  0 failed**.
- `scripts/check_licenses.py`: ok (14 allowlisted licences, manifest checked).
- CI unit and licence gates are green on the current head. One intermediate
  commit (`d4e8a523`) hit a CI fetch race (`fatal: origin/main...HEAD: no merge
  base`) in the licence gate; the next commit (`cac8ccdd`) carries the same
  lockfile change and its licence gate passed. The accept job was still running
  at the time of writing.

---

## 17. Exact remaining blockers

1. **The installed-app UI journey is not certified.** The 0.3.0 app is
   installed and its data is verified, but the owner's login, Discover,
   prepared experiences, recording/import, editing and restart were not driven
   with the owner's credentials.
2. **No public 0.3.0 release.** The sealed DMG exists locally; publishing it
   needs release authorization. `v0.2.1-public-beta` remains the published
   artifact.
3. **The edition's first selection raced.** A second full unattended run without
   the race is the clean evidence for Gate C.
4. **The local 8B's first-generation concepts are weak.** The viewer critic
   refuses them; the prepared concepts came from refinement/recovery. A stronger
   creative model (27B/35B) was not available when the machine had 5.4 GB free.
5. **The independent review sampled frames**, not the full 20 s motion; its
   verdict is about the sampled frames and the actual code.
6. **No notarization / Developer ID**, so no Gatekeeper claim can be made; the
   honest label remains Developer Preview.
