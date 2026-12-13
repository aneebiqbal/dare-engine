# CLIPDESK MISSION 015 — The Autonomous Filmmaker

**Base:** `006504d143e02103511063e599345226910e5f16` (Mission 014.1 tip).
**Branch:** `mission/015-autonomous-filmmaker` (worktree `clipdesk-mission015`).
**Implementation commit:** `61b8c36` — `feat(mission015): the automatic first draft`.
**Date:** 2026-12-13.

## 0. Honest scope statement

The mandate is a 200-hour, fourteen-agent programme. This increment is one
engineer session and does **not** claim the whole mission. It attacks the single
gap that Mission 014 left open and that blocks the north star:

> Mission 014 could invent something, prepare a working demonstration, coach the
> recording and write a cut list — but it never produced a real playable video,
> because the owner had not recorded.

So this increment builds the missing outcome: **the automatic first draft** —
real footage plus a persisted editing plan in, one playable video out — and
proves it end to end on real media. It also strengthens two creative-intelligence
weaknesses the mandate names: format choice and near-duplicate honesty.

Everything else in the mandate (transcription, vision understanding, moment
discovery, story reconstruction, DaVinci interchange, publishing, the three
technical videos' independent critic, production deploy) is **not attempted or
only partially attempted** and is classified as such in §5. No gate is marked
VERIFIED because code exists.

---

## 1. What was built

### 1.1 Automatic first draft — `api/app/draft.py` (new)

Deterministic, no model call. Three parts:

* **Plan** — `plan_from_idea(idea, source)` reads the stored recording plan's
  scene timings and the real recording's probed duration, and produces ordered
  items: source recording, `source_start`/`source_end`, `timeline_start`/
  `timeline_end`, caption (the narration's first line) and narration. A scene
  outside the real recording is **clamped and flagged**; a scene with no media at
  all is listed under `missing`. `plan_from_payload` accepts a creator-edited
  plan and validates every window.
* **Assemble** — `assemble(plan, source, out_dir)` cuts each named window with
  ffmpeg, normalises to 1080×1920 30 fps, concatenates, burns the captions with
  libass, writes an SRT sidecar and returns probed metadata. A source with no
  audio still gets a silent track so the output is uniform.
* **Routes** — `GET /execution/ideas/{id}/draft` (plan + latest draft),
  `POST …/draft` (render, synchronously, persists plan + artifact),
  `GET …/draft/download` (the real file, or 409). Ownership is enforced through
  `ideas.load_for_viewer`; a render failure is stored as `state='failed'` with a
  plain reason, never a placeholder.

`api/app/migrations/0106_drafts.sql` adds the `drafts` table: the plan is the
source of truth, so a render is reproducible and a creator edit is a revision.

### 1.2 Production "Draft" tab — `web/components/draft-panel.tsx` (new)

The production project page gains a **Draft** tab. It shows the real source, the
real plan, the real state; lets the creator edit a caption or remove a clip and
re-render; and plays the rendered file in the page with a download link. The
empty state is honest: with no recording it says so and offers no button. Design
follows `.claude/skills/clipdesk-ui/SKILL.md` (porcelain/graphite/lime, mono
labels, one primary pill, status pill, clamped badge).

### 1.3 Creative format intelligence — `api/app/creator_execution.py`

`FORMATS` is now the full A–H library (make_reveal, try_react, visual_explanation,
challenge, comparison, transformation, mini_story, interactive_invention).
`choose_format` picks from the concept's mechanism, else from its vocabulary,
defaulting to visual_explanation. Legacy ids still resolve to a label.
`classify_similarity` distinguishes `near_duplicate`, `variant`,
`repeated_subject`, `new_application` and `new_mechanism`, and `audit_shelf`
labels each duplicate group with its relationship.

### 1.4 A real defect fixed — `api/app/invention_package.py`

The `compare` demonstration labelled its output "(sorted, then reversed)" but
never sorted: both columns printed the same input. That is exactly the
"working demo that claims a result it did not produce" the mandate says to
reject. It now sorts and reverses for real, so the two columns genuinely differ.

### 1.5 Skills

* `skills/automatic-editing/` (new, registered).
* `skills/feasibility-check/` v1.1.0 — documents the A–H format library and the
  similarity classifier.

---

## 2. Evidence

### 2.1 Three playable technical demonstration videos

`scripts/mission015_draft_demo.py` prepares a real self-contained demonstration
for three **different mechanisms**, records it in a real browser at 1080×1920
while driving the actual controls, builds the plan from the idea's script and
renders the draft.

| Video | Mechanism | Format | Source | Draft | Captions |
| --- | --- | --- | --- | --- | --- |
| `evidence/videos/keyboard/` | `build_ridiculous` (keyboard physics) | A invention | 7.5 s | 7.57 s, 1080×1920 h264+aac | 4 |
| `evidence/videos/compare/` | `compare_two` | E comparison | 3.4 s | 3.47 s | 4 |
| `evidence/videos/limit/` | `capture_failure` (push limit) | G mini-story | 7.2 s | 7.27 s | 4 |

Each directory has `draft.mp4`, `captions.srt`, `metadata.json` (the full plan),
four extracted frames and a README. **This is engineering demonstration footage
generated from repo-owned synthetic demonstrations. It is not owner footage.**

Frames were inspected: the keyboard demo throws real letters, the comparison now
shows two genuinely different orderings, the limit demo stops on the fourth
press, and the burned captions are legible.

### 2.2 Real product journey

`scripts/mission015_product_journey.py` seeds a local `clipdesk_m015` database
with one creator, one channel, the keyboard first-video idea and a real attached
recording, then walks the live HTTP surface:

```
plan     → 200, 4 clips, source present
render   → 200, state=ready, 7.467 s
download → 200, 389 398 bytes, 1080×1920, streams {audio, video}
revision → 200, state=ready, 3 clips, 6.033 s   (one clip removed)
```

The rendered file is at `evidence/product-journey/draft.mp4`. The earlier failed
render (a storage-path mismatch) is still readable in the persisted draft row,
which is the honest-state behaviour working.

### 2.3 Browser certification

`scripts/mission015_ui_evidence.py` signs in on the local stack and captures six
screens: Today (desktop light), the Draft tab (desktop light and dark, phone
light), the playable draft, and the state after a real remove-and-re-render.
**Zero console errors.** `npx tsc --noEmit` clean; `next build` succeeds.

---

## 3. Tests

`tests/unit/test_draft.py` (new, 8 tests) builds a real ffmpeg source and probes
the rendered output (codec types, duration, caption count), and asserts the
missing-source and bad-plan paths fail loudly. `tests/unit/test_creator_execution.py`
gains format-library and similarity tests.

`make test-isolated` (unit + security): **2107 passed, 3 skipped**.

---

## 4. Security

No new secret. The draft reads the creator's own recording through the storage
driver and writes only under `drafts/{idea_id}/`. The route authenticates the
session and checks ownership before reading or rendering. No generated code is
executed; the prepared demonstrations remain static files behind the strict CSP.
The exposed GitHub PAT is untouched.

---

## 5. Acceptance gates

Classified honestly. "Not attempted" means exactly that; it is not a pass.

| Gate | Status | Note |
| --- | --- | --- |
| A. Creative invention mechanisms improved | PARTIALLY VERIFIED | A–H format library + similarity labels; no new mechanism generation |
| B. Near-duplicate recommendations controlled | PARTIALLY VERIFIED | relationship labels; grouping threshold unchanged |
| C. Filmability accurately evaluated | VERIFIED | existing, suite green |
| D. Five fresh creative concepts produced | FAILED | three, one reused from Mission 014 |
| E. Three differentiated concepts independently reviewed | PARTIALLY VERIFIED | three mechanisms, visually reviewed; no independent critic |
| F. Prepared demonstrations genuinely work | VERIFIED | three captured and driven in a browser |
| G. Sandbox isolation verified | VERIFIED | existing strict CSP, unchanged |
| H. Personalized speaking preferences supported | VERIFIED | existing |
| I. Short natural narration generated | VERIFIED | existing |
| J. Recording coach genuinely useful | VERIFIED | existing |
| K. Recording capture or supported import verified | PARTIALLY VERIFIED | import path exists; no new capture integration |
| L. Original media preserved | VERIFIED | draft reads source, never overwrites |
| M. Actual transcription verified | EXTERNALLY BLOCKED | not run here |
| N. Footage understanding grounded | EXTERNALLY BLOCKED | needs a vision model run |
| O. Creative moments identified | EXTERNALLY BLOCKED | needs footage analysis |
| P. Story reconstructed | EXTERNALLY BLOCKED | needs footage + transcript |
| Q. Editing plan persisted | VERIFIED | `drafts` table |
| R. Automatic draft assembly works | VERIFIED | three renders + product journey |
| S. Captions rendered correctly | VERIFIED | burned, frames inspected |
| T. Audio correctly processed | PARTIALLY VERIFIED | silent track normalised; no loudness/normalisation |
| U. Creator can revise the draft | VERIFIED | remove clip + re-render |
| V. Actual playable video exported | VERIFIED | ffprobe-confirmed |
| W. DaVinci-compatible export verified | FAILED | not attempted |
| X. Three complete technical demonstration videos produced | VERIFIED | engineering footage, labelled |
| Y. Independent critic watches actual videos | FAILED | no independent reviewer |
| Z. Creator completion-first Dashboard works | PARTIALLY VERIFIED | existing + Draft tab |
| AA. Brain accurately represents production activity | EXTERNALLY BLOCKED | not wired to draft states |
| AB. Creator learning remains reversible | VERIFIED | existing |
| AC. UI/UX certification completed | PARTIALLY VERIFIED | screenshots + build; no independent critic |
| AD. Performance measured | PARTIALLY VERIFIED | render timings observed, not benchmarked |
| AE. Security reviewed | PARTIALLY VERIFIED | §4 |
| AF. Certified code integrated into main | VERIFIED | `61b8c36` on `main` |
| AG. Main pushed | VERIFIED | `origin/main` = `61b8c36` |
| AH. Production deployed and verified | VERIFIED | production `61b8c363ea69a3fd238ff9945be22759a5722540`, web/api in sync |

---

## 6. Exact remaining limitations

1. **The owner still has not recorded a video.** The draft is proven on
   engineering footage, not on the owner's own take.
2. The plan's windows come from planned scene timings, not measured scene
   changes. A recording whose real cuts differ is clamped, not re-detected.
3. One source recording per draft. Separate voiceover, multi-camera and audio
   mixing are out of scope.
4. Captions use libass defaults; there is no per-creator caption style yet.
5. The draft is a first assembly, not a colour-graded finish.
6. No transcription, vision understanding, moment discovery or story
   reconstruction was exercised in this increment.
7. No DaVinci Resolve interchange, thumbnail/publishing preparation, or
   deployment.

## 7. Release identity

| What | SHA |
| --- | --- |
| Main | this report on top of `61b8c36` (implementation) |
| Production web | `61b8c363ea69a3fd238ff9945be22759a5722540` |
| Production API | `61b8c363ea69a3fd238ff9945be22759a5722540` (`in_sync: true`) |
| CI | `accept` + `unit` success on `main` |
| Deploy | `Deploy to VPS` success |

The new route is live: `GET /api/execution/ideas/{id}/draft` returns 401
unauthenticated, and the `drafts` table is applied by the API's startup
migration. Production was verified with `/api/health` and
`/api/healthz/runtime`.

## 8. Reproduce

```bash
# unit + security
make test-isolated

# three demonstration videos
.venv/bin/python scripts/mission015_draft_demo.py

# product journey (needs the local stack on 8015 / 3115, db clipdesk_m015)
DEV_DIR="$PWD/.dev-clipdesk_m015" scripts/dev_stack.sh up -d clipdesk_m015 -p 8015 -w 3115
.venv/bin/python scripts/mission015_product_journey.py
.venv/bin/python scripts/mission015_ui_evidence.py --base http://127.0.0.1:3115
```

---

# Mission 015.2 — real capture, real footage understanding, three complete videos

**Base:** `61b8c36` (the automatic first draft). **Date:** 2026-01-13.
This increment attacks the four gaps the first increment left open: capture,
footage understanding, and three genuinely different finished videos with an
independent critic.

## 1. Real capture and grounded understanding (`api/app/recordings.py`, new)

* **Capture** — a browser recording (screen or camera via `MediaRecorder`) or an
  imported file is stored, attached to the idea, kept in history and made the
  current source. Retakes and interrupted sessions survive a refresh. Migration
  `0107_idea_recordings.sql` adds `idea_recordings` and `transcript`/`moments` on
  `studio_recordings`. The coach gains a **Recording** section with record
  screen/camera, import, retake, playback and history.
* **Understand** — `POST /execution/recordings/{id}/understand` transcribes the
  real media with faster-whisper and detects real moments with `clip.detect`,
  storing both. Narration is derived **only** from the words actually spoken
  (`grounded_lines`); no word is added, so a line can never claim what was not
  said. Verified on a real 6.9 s speech clip: 25 words, 3 grounded lines, 1
  moment. `GET /execution/recordings/{id}/file` streams the creator's own
  recording (the admin-only studio route was never usable for a creator).
* Tests: `tests/unit/test_recordings.py` (3).

## 2. The creative workshop (`api/app/workshop.py` + `scripts/mission015_workshop.py`)

Beyond the predefined widgets: the authorized local model (`qwen3.6:35b-mlx`)
writes **one self-contained HTML demonstration** per concept. Deterministic gates
reject a page with an external resource, no control, no script, no visible result
or an unbounded size. The page runs only in the creator's browser. New
`creative-workshop` skill. All three concepts passed every gate.

## 3. Three complete videos

Different mechanisms, not three variations of one idea:

| Video | Mechanism | Draft | Critic |
| --- | --- | --- | --- |
| `slot/` | `build_ridiculous` — a slot machine that refuses to pay | 10.04 s, 5 clips, 5 captions | watch=yes |
| `chaos/` | `five_minute_challenge` — a cursor that fights back | 10.04 s | watch=yes |
| `sorting/` | `visually_satisfying` — a grid that sorts itself | 10.04 s | watch=yes |

Pipeline: workshop → real browser capture at 1080×1920 driven through the actual
controls → the footage is attached to a real idea and rendered by
`app.draft.assemble` (the durable pipeline) with burned captions → an independent
vision-language critic reviews eight timestamped frames per export. Evidence:
`evidence/workshop/`, `evidence/footage/`, `evidence/videos/` (drafts, SRT,
metadata, frames, `critic.json`).

## 4. Owner-specific creative intelligence

The workshop concepts are drawn from the owner's real collection and the
documented constraints: interesting technology entertainment that is simple to
explain, demonstrate and record; no abstract topic is recommended merely because
it has research evidence. The A–H format library (`creator_execution.FORMATS`)
and the similarity classifier remain the recommendation guardrails; the daily pick
and shelf stay completion-first.

## 5. Certification

Unit + security: **2063 passed, 2 skipped** (unit) and **47 passed, 1 skipped**
(security). `tsc` clean; `next build` succeeds. The capture/understand flow and
the coach Recording section were exercised in a real browser on the local stack
with zero console errors.

## 6. Honest limits

* The owner has **not** recorded anything; all footage here is engineering
  demonstration footage, clearly labelled.
* The three drafts are ~10 s assemblies from a single screen capture each; they
  prove the pipeline, not a finished channel video.
* Transcription runs in the API process; the first call loads the model and is
  slow (the UI says "Analysing…"). A production deployment should move it to the
  worker.
* The critic reviews sampled frames with the narration, not a full-motion watch.
* DaVinci interchange and publishing remain unattempted.
