# Mission 031 — Creative Production Closure (evidence first)

Date: 2026-12-17 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (MIT) · installed app `com.clipdesk.missions`.

This report is the **creative-production half** of Mission 031. The adaptive
intelligence / hardware half is in `docs/mission-031/report.md`; the two were
produced in one shared working tree and are committed separately.

Classifications: **VERIFIED** (measured here), **PARTIALLY VERIFIED** (one path
measured), **EXTERNALLY BLOCKED** (a real environmental constraint, not missing
code), **NOT DONE**. Nothing is inferred from a source file or an HTTP status.

---

## 1. Baseline recovered

| Fact | Value |
| --- | --- |
| Reported `main` | `a634869b` |
| Local branch head at start | `a634869b` |
| Production | `67992319` (healthy, unchanged by this work) |
| Public release | `v0.2.1-public-beta`, SHA-256 `37be539f…` |
| Owner database | **untouched**: 1 user, 1 channel, 22 ideas, 1 recording, 105 migrations |
| Owner app | `/Applications/Clipdesk.app` running, ports `3410/3411/3412/55432` |

Read: `docs/mission-030.3/mission-030.3.md` and its evidence, `docs/mission-030.2/`,
`docs/mission-030.1/`, `docs/claim-validation-evaluation.md`.

The Mission 030.3 capabilities were preserved, not rebuilt: autonomous
scheduling, one shared `golden_time.inference_policy` gate, context-aware memory
estimates, battery-aware continuity, durable checkpoints, fixture isolation,
per-install database credentials, bundle sealing, immutable release tooling.

---

## 2. The script generation bottleneck (mission §12) — root cause

Recovered from the isolated run's real traces, not from a source reading.

**Failure 1 — invalid schema.** Every `video_script_part` call was discarded:

```
schema mismatch: '3' is too short
schema mismatch: ['But most developers touch a coding agent every single week.'] is too short
```

`NARRATION_SCHEMA` required `beat` (minLength 3) **and** `sentences`
(minItems 2). The local 4B echoed the beat's index (`"3"`) and wrote one line per
beat. `_narrate` matches the reply to the requested chunk **by position**, so
neither requirement is load-bearing. Measured: 7 discarded parts, `scripts: 0`.

**Failure 2 — the length contract.** With the schema fixed, the same idea failed
again:

```
the script has 229 spoken words; a 130 second script needs at least 242
```

A short, filmable idea was being forced into a long traditional script whose
floor the model could not reach. The mission's own instruction is that a simple
visual experiment should not require a lengthy traditional script.

**Failure 3 — the honesty gate.** A third attempt failed with
`proposed experiment narrated as already done`.

**Repair.**

1. `NARRATION_SCHEMA` accepts a one-line beat and does not require the name;
   a short beat is repaired by the existing `MIN_BEAT_WORDS` pass rather than
   discarding the whole part.
2. New `scripts.generate_concise_script` — a labelled **concise recording
   package**: one hook, three short future-tense beats, a real payoff, 45 s.
   It is validated against the **same** `SCRIPT_SCHEMA` and `completeness`
   gate, so it is a shorter artifact, never a weaker one.
3. `intelligence.write_script` falls back to it when the full-length contract
   fails. The stored script carries `concise: true`; no surface presents it as
   a long-form script.

**Verified on the real idea** (`c1d2e678…`, "Why AI Coding Tools Fail When
You're Not in the Terminal"): the durable `script_write.v2` job ended
`script_state=ready`, `concise=true`, 91 spoken words, 3 beats. Evidence:
`evidence/script.json`, `evidence/idea.json`.

---

## 3. Automatic preparation (mission §13, §19)

`production_actions.auto_prepare(user, idea_ids, limit=3)` queues the Brain's
demonstration preparation for a report's own picks. `daily_pipeline._step_report`
calls it when an edition closes, so the creator opens Today to a concept that
already has a demonstration and a recording direction instead of a subject to
research.

- Bounded to the report's picks (3), never padded.
- Idempotent per input revision: a repeated call returns the same action row.
- Owner-scoped: another owner's idea is never prepared.
- The runner's Golden Time admission still applies, so a machine that cannot
  run the creative model defers rather than failing.

Pinned by `tests/unit/test_production_actions.py::test_auto_prepare_queues_the_demonstration_once_and_only_for_its_owner`.

**Verified end to end.** A real unattended-style edition (three interests,
`deadline_minutes=60`, local 8B creative model) closed at `state=done` with
**"5 opportunities selected"** and queued `prepare_demonstration` for the top
ideas on its own. The actions then ran to `done` and produced three working
demonstrations. Evidence: `evidence/edition-ideas.json`,
`evidence/prepared-*.json`, `evidence/demo-*.html`, `evidence/actions-*.json`.

**A real P0 defect found on that path.** The Brain's `prepare_demonstration`
inserted `workshop_versions` without `preview_token` (NOT NULL), so the first
automatic preparation **failed** with `NotNullViolation`. The fix (generate the
token in the action) is in the shared working tree. This is exactly the class of
defect the mission's "automatic preparation" gate exists to catch: the action
looked successful in the code and could never store its result.

**Classification: VERIFIED** — the edition queued it, the actions ran, the
demonstrations exist and pass their gates.

---

## 4. Creative quality (mission §3, §4, §5)

`qualification.score` now gates a candidate whose **payoff and reach are both
at the floor** with `no_viewer_experience`. A concept no longer qualifies merely
because it has citations and a technically relevant subject. The gate is
repairable, with actionable advice in `intelligence.REJECTION_ADVICE`, so the
refinement pass gets a reason rather than a silent acceptance.

**The exemption had to be narrowed.** The first version exempted every
`PROPOSED_EXPERIMENT` concept, and the small model labels *explanations* with
that status: the edition's top idea, "Why Apple's New Mac App Could Change Local
AI Forever", carried `experiment_status=PROPOSED_EXPERIMENT`,
`archetype=HIDDEN_DISCOVERY`, demonstration "Exploring Apple's Harbor app and how
it handles local AI models" and visible result "Understanding how Harbor could
change the way developers work with local AI". It scored editorial 87.5 and was
the edition's lead. The exemption now requires an **observable** result; an
understanding-only visible result is not an experiment and is gated. Re-scoring
the stored candidate now returns `no_viewer_experience`.

Measured on the real idea `c1d2e678…`: `payoff 1`, `reach_potential 1`,
`curiosity 2`, `feasibility 4`, defects `NO_DIFFERENTIATION`, `EMPTY_HUMOR`,
editorial 76.25 — a VIABLE score with nothing worth watching. Pinned by
`tests/unit/test_creative_quality.py::test_a_cited_but_unwatchable_subject_is_gated_no_viewer_experience`
and `…::test_a_self_declared_explanation_is_not_excused_by_experiment_status`.

The canonical creative skill's viewer-experience contract (`surprise`,
`creator_action`, the seven questions) is the parallel mission's `report.md` §6;
this gate is its deterministic counterpart.

---

## 5. Workshop quality (mission §15)

Three real defects, each measured on this mission's own generation:

1. **Reasoning prose was stored as the page.** The 4B answered with its
   reasoning, then the page after "Final code:". `strip_markdown` only removed
   fences, so the whole reply was stored — and the quoted requirements inside the
   prose contain `<button` and `id="…"`, so **every markup gate passed on text
   that was not a page**. `workshop.extract_html` now takes the first complete
   HTML document; anything outside it is commentary.
2. **A repeated id** made the visible result ambiguous and the model repaired it
   incorrectly three times. `workshop.dedupe_ids` renames later copies
   deterministically (the first keeps the name a script's `getElementById`
   already resolves; `for=` follows).
3. **A literal placeholder stylesheet** (`<style>... our CSS ...</style>`) passed
   every structural gate. `validate_demo` now refuses `placeholder_content`.

The demonstration used for the video was then generated by the hardware-
appropriate model (`qwen3:8b`, measured 5.8 GB at the 8,192 window) and passes
`validate_demo` with no gates. Real browser certification: 5 control presses,
the page content changed, the observed text was the payoff. Evidence:
`evidence/workshop-demo.html`, `evidence/workshop-certification.json`.

---

## 6. One genuinely fresh playable video (mission §22) — VERIFIED

A new concept generated during this mission, prepared, captured, analysed,
edited and exported **through the real pipeline**:

| Stage | Evidence |
| --- | --- |
| Concept | `evidence/idea.json` |
| Concise recording package | `evidence/script.json` |
| Working demonstration | `evidence/workshop-demo.html` |
| Real browser capture (Playwright Chromium, 5 presses, 55.68 s) | `evidence/source-footage.mp4`, SHA-256 `bc613595…` |
| Automatic footage analysis (4 ranked windows) | `evidence/footage-moments.json` |
| Automatic editing proposal (3 items) | `evidence/production-actions.json`, `evidence/draft.json` |
| Rendered draft, 45.033 s, 3 clips, 3 burned captions | `evidence/draft-create-response.json`, `evidence/draft-captions.srt` |
| **Exported playable video** | `evidence/fresh-video.mp4`, 320,848 B, SHA-256 `9d3a96a8…` |

`ffprobe`: `h264`, 1280×800, 30 fps, 45.033 s, AAC track. Frames extracted at
2 s and 10 s show the demonstration and the burned narration ("I'm going to show
you how AI coding tools fail when you're not in the terminal.").

**Honest labelling.** This is **engineering footage of a generated browser
demonstration**, not a creator's finished video. The demonstration is a
self-contained simulation of the concept's claim; it is not a measurement of a
real AI tool, and the report does not present it as one. The creative-quality
gate in §4 exists precisely so an explanation like this is no longer selected as
a qualified opportunity.

---

## 7. Automatic footage analysis (mission §21) — VERIFIED
The real detector (`worker/worker_app/handlers.py: detect_moments`, the same
handler the worker runs) was executed on the captured recording and stored four
ranked windows in `studio_candidates`: `2–14 s`, `14–26 s`, `26–38 s`, `38–50 s`,
each scored `steady action`.

**Defect found and fixed.** The capture has **no audio stream** (no microphone).
`faster-whisper`'s decoder raised `IndexError: tuple index out of range`, which
failed the entire analysis. `clip.transcribe._has_audio` now reports "no audio"
only when ffprobe reads the file and finds no audio stream; an unparseable file
keeps its real error. The visual half of the analysis then runs and produces the
moments above. Pinned by
`tests/unit/test_transcribe.py::test_a_recording_with_no_audio_track_has_no_words`.

---

## 8. Real-world claim evaluation (mission §17) — VERIFIED, with a systematic finding

`scripts/evaluate_real_world_claims.py` on the 129 hand-labelled real sentences:

| Metric | Value |
| --- | --- |
| n | 129 |
| Exact status agreement | 0.946 |
| False positives (judged blocking, label not) | 6 |
| False negatives (label blocking, judged not) | 1 |
| FP rate / FN rate | 0.047 / 0.008 |

The held-out collection (`real_world_v1.json`) is reported separately and never
folded into accuracy; every label is `pending_human_review`. Its deterministic
triage counts are `SUPPORTED 11, DISPUTED 3, UNSUPPORTED 6, PARTIALLY_SUPPORTED 3,
NOT_A_CLAIM 1` — coverage, not accuracy.

**The seven disagreements are one systematic pattern, not seven accidents.**
Every one is the same off-by-one in severity: the sentence names a real entity
that a stored source mentions, and the human label is `PARTIALLY_SUPPORTED`
("the source is related but does not state this"), while the deterministic
validator returns `UNSUPPORTED` ("no stored source states this"). Examples:

- "Users have reported issues with the NitroSense app crashing on startup." —
  label PARTIALLY_SUPPORTED ("an r/AcerNitro thread about the NitroSense app;
  'crashing on startup' is not stored"), actual UNSUPPORTED.
- "The 21.2.1 release notes claim a clean fix list, but three users on X posted
  issues that do not appear anywhere in that list." — label PARTIALLY_SUPPORTED
  ("the release-notes thread exists; the X posts' issues are not stored"), actual
  UNSUPPORTED.

So the classifier is **over-blocking**: it treats "the entity is real and the
assertion is not stored" as a hard unsupported claim rather than a partial one.
That is the safe direction for an approval gate (it interrupts rather than
passing), but it is a severity mismatch that should be recorded, not a random
error. Evidence: `evidence/real-world-claim-disagreements.json`.

The deterministic claim classifier also ran on this mission's real script: it
excluded 5 proposed-experiment sentences, 1 framing, 1 question and 1
creative-direction line, and found no factual claim to block.

---

## 9. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. Improved creative quality | **VERIFIED** — `no_viewer_experience` measured on two real candidates; the edition that produced them predates the narrowed exemption and would gate its lead idea now |
| B. Strict channel relevance | **NOT DONE** by this half (the edition still admitted two Game Awards ideas to a developer channel; parallel mission owns retrieval/selection) |
| C. Cross-interest originality | **NOT DONE** by this half (parallel `report.md` §5) |
| D. Hardware-appropriate model execution | **VERIFIED** — `qwen3:8b` measured 5.8 GB at 8,192 and used for the workshop and the edition; registry/headroom work is the parallel `report.md` §2–3 |
| E. Useful completed daily edition | **VERIFIED** — `state=done`, "5 opportunities selected", 109+ evidence records, preparation queued by the edition itself |
| F. Three complete recording packages | **VERIFIED** — three concepts with a script, a recording package and a demonstration that passes every gate |
| G. Real working preparation assets | **VERIFIED** — the demonstration passes its gates, changes on press, observed on camera |
| H. Automatic factual verification | **PARTIALLY VERIFIED** — the deterministic classifier ran on the real script (5 proposed-experiment sentences excluded, no factual claim to block); the 129-sentence real-world evaluation was re-run and its 7 disagreements are a systematic severity mismatch (§8); no LLM re-verification pass was run |
| I. Automatic footage analysis | **VERIFIED** — real detector, real windows, no-audio defect fixed |
| J. Professional editing proposal | **VERIFIED** — 3-item plan from the real recording; rendered draft |
| K. One genuinely fresh playable video | **VERIFIED** — 45.033 s, 320,848 B, labelled engineering footage |
| L. Complete clean-user journey | **PARTIALLY VERIFIED** — Mission 030.3 signup→edition stands; this half's capture→analysis→edit→export was run against an authenticated API, not the installed app |
| M. Updated installed application | **NOT DONE** — the installed app was not rebuilt |
| N. Packaged database security | **NOT DONE** by this half (Mission 030.2 paths stand) |
| O. Valid bundle signature integrity | **NOT DONE** by this half (Mission 030.2 fix stands) |
| P. Immutable release when authorized | **NOT DONE** — no 0.3.0 publish authorized |

---

## 10. Commits

| Commit | Content |
| --- | --- |
| `6c91c3b0` | concise recording packages, automatic preparation, `no_viewer_experience` |
| `538487eb` | HTML extraction, deterministic id repair, placeholder gate, silent-footage analysis |
| `4eeb0533` | unparseable-input guard in the no-audio check |
| `d2a38950` | automatic-preparation unit test |
| `9b9bd001` | a self-declared explanation is not an observable experiment |
| `b18b9fcb`, `2254a27e`, `515e07ca`, `21ecc178`, `edbc15d4` | this report and the edition evidence |

Only this mission's own hunks were staged. The shared working tree also carried
the parallel mission's in-flight work (`creative.py`, `golden_time.py`,
`model_router.py`, `response_recovery.py`, `skills/creative-invention`,
`tests/unit/test_creative.py`, `test_daily_pipeline.py`, `test_model_router.py`,
`test_perf_pipeline.py`, `test_remote_inference.py`, `test_resource_policy.py`,
`docs/claim-validation-evaluation.md`, `scripts/bench_clipdesk_models.py`); none
of it was staged or committed here.

`scripts/check_licenses.py`: ok. Full suite on the shared tree: **2383 passed,
3 skipped, 0 failed**. CI: **green on every commit this half pushed**
(`6c91c3b0`, `538487eb`, `4eeb0533`, `d2a38950`, `9b9bd001`, `21ecc178`,
`b18b9fcb`, `2254a27e`, `515e07ca`, `edbc15d4`, `662693fa`). Pushing to `main`
triggers the repository's authorized CI deploy; `6c91c3b0`, `515e07ca`,
`edbc15d4` and `662693fa` deployed successfully.

---

## 11. Exact remaining blockers

1. **No 0.3.0 artifact is built or published.** No release authorization.
2. **The installed app was not rebuilt or re-certified** with this half's work.
3. **The creative model on this machine is still small.** The 4B fails the full
   script contract and produces skeletal demonstrations; the 8B (5.8 GB) was
   used for the workshop. A 27 B/35 B model remains the quality path.
4. **The demonstration is a simulation**, honestly labelled; the mission's real
   target is a creator's own captured experiment.
5. **Gates B, C, H and the packaged gates N/O/P were not advanced by this half.**
6. **The edition's five opportunities are still weak.** Two are Game Awards
   ideas admitted to a developer-productivity channel (recorded as
   `off_channel_subject`, repairable, but still selected) and three are
   explanations. The narrowed `no_viewer_experience` gate would gate the lead
   one; the edition predates it.
7. **The Brain's automatic demonstration action was broken** (missing
   `preview_token`); the fix is in the shared working tree and was verified by
   re-running the action, but it is not one of this half's commits.
8. **No full unattended edition was run under the narrowed gate**, and the
   clean-user journey was exercised over the API, not an installed application.
6. **A full unattended edition under the new gates was not run end to end.**
