# CLIPDESK MISSION 014 — Creative Invention, Assisted Production and First Video Completion

**Base:** `71f47ec` (Mission 013 tip). **Date:** 2026-01-13.
**Design north star:** `web/app/landing/` and `.claude/skills/clipdesk-ui/SKILL.md`.

The objective was to close the gap between a recommendation and a finished
video. This report is honest about the one thing that is still true: **the owner
has not recorded a video.** What changed is that the product can now invent a
small thing, prepare a working demonstration for it, coach the recording, and
assemble the footage — and every one of those steps is real and verified.

---

## 1. What was audited

The owner's actual collection was read through the authorized production session
(read-only): **242 ideas** — 211 on Breakthrough Pulse, 26 on hasnifx, 5 on
Clipdesk. Many are near-duplicates of each other. The full title/state list is in
`evidence/owner-ideas.tsv` (see `scripts/mission014_seed_local.py` for the
compact concept/script export of the ten representative ideas in
`evidence/owner-ideas.json`).

The Mission 013 shelf audit was run over the real 211 Breakthrough Pulse ideas:
12 immediate-record shortlist entries, 17 held by hard gates, 5 near-duplicates,
0 simplifiable without a smaller action, 3 future projects. The daily pick was
"AI Solves A 2011 Internet Frustration" — a real, filmable idea, but a drier
"test a forum post" premise than the owner's own best material.

**Best existing ideas the owner could realistically make today** (from the real
collection, judged against the stated constraints — no purchases, no face
required, ~30 minutes of recording):

1. **"I will build A Slot Machine That Refuses To Pay Out (Legally)"** — a small
   invention; build the smallest rigged-but-legal slot machine and show it
   refusing to pay. Mechanism: build something ridiculous.
2. **"The Game That Only Exists In Text"** — a small invention; a game with no
   graphics, only text, played on screen.
3. **"Why My Browser Refused To Forget Me"** — a browser experiment; no build,
   screen recording only, genuinely odd payoff.

The audit confirms the Mission 013 finding: the shelf is deep but the ideas are
mostly "subjects to discuss", not "things to build and show". That is the gap
Mission 014 closes.

---

## 2. What was built

### 2.1 Assisted preparation (`api/app/invention_package.py`, new)

Deterministic, no model call. `invention_package(idea, prefs)` produces:

- the **minimum viable invention** (one sentence);
- **exact functionality** (one screen, one input, one visible output);
- a **simple visual design** (layout, elements, palette, motion, reference);
- the **tools**;
- a **ready-to-paste coding-agent prompt**;
- **demonstration steps**, **recording opportunities**, a **test procedure**;
- an honest `demo.available` flag.

`POST /execution/ideas/{id}/prepare` writes a **real, self-contained HTML
demonstration** into an isolated sandbox directory and returns a capability
preview URL. Generated code is never executed on the server: the preview is a
static file served with a strict CSP (`default-src 'none'`), so the creator's
browser runs it and nothing can reach the API, the database or a credential. The
web proxy now forwards those security headers.

The demo widgets are real interactions: a ridiculous app, a keyboard with
physics, an annoying tool, a side-by-side comparison, a timed challenge, a
misconception test, a measured task, a satisfying transformation, a limit test,
an unusual-website test. Mechanisms that need a person, a live model or an
external site report `demo.available = false` and ship the build prompt instead
of a fake interaction.

### 2.2 Demonstration-first workflow

The idea page now carries the assisted-preparation panel, and the production plan
carries the cut list. A script is never a prerequisite: the workflow is
invent → prepare → try → capture → observe → narrate → edit → finish. The action
plan's outcome remains "we will see"; no result is invented.

### 2.3 One-screen recording coach (`/record/[ideaId]`)

The coach keeps one shot, one line, show/do/complete, and adds the actions the
brief asked for: **Skip face camera**, **Use voiceover**, **Make this easier**,
**Record again**, **Mark recorded**, **Continue**, plus a visual reference line.
Every action persists (approach, face preference) or advances the shot; progress
survives a refresh.

### 2.4 Practical editing assistance (`creator_execution.assembly_plan`)

The plan and the export package now carry an ordered clip list: which recording,
which section to keep, the spoken line, what appears on screen, where to cut, an
optional caption, and plain-language instructions. It says honestly whether a
draft can be assembled from real footage; with no recording attached it says so
rather than implying a finished video. The production plan page renders it as
**Cut list · beginner assembly**.

### 2.5 The idea shelf, wired into the channel workspace

`GET /execution/channels/{id}/shelf` is now a **Shelf** tab on the channel page,
in plain collections: **Make today**, **Needs simplification**, **Future
projects**, **Similar ideas**, **Already explored**. Nothing is deleted. A
**Simplify into a filmable version** action creates a smaller, filmable idea and
leaves the original untouched (`POST /execution/ideas/{id}/simplify`, verified:
it created a new idea with verdict `film_today`).

### 2.6 Completion first

Today already led with an unfinished recording; now the recommendation is
suppressed while a recording is unfinished, and the creator can explicitly ask
**Not this one? Show another idea**. New recommendations are never pushed over a
video in progress.

### 2.7 Skills

`creative-invention` v1.1.0 hands selected concepts to a new
`invention-preparation` skill (registered, `app.invention_package:invention_package`).
`production-planning` documents the cut list. No competing registry was added.

---

## 3. Three real creative packages (fresh generation, independent critic)

`scripts/mission014_invent.py` calls the authorized local creative model
(**`qwen3.6:35b-mlx`** through Ollama) with a bounded JSON prompt, applies the
deterministic breadth gates, then a **separate independent critic pass** reviews
each concept on watchability, makeability, explainability, visual interest,
preparation, payoff and finishability. Rejected concepts are fed back as avoid
list; the run stops only when three concepts survive. Raw model output is saved
per attempt under `evidence/`.

Three concepts survived (`packages/concept-1..3.json`, `summary.json`):

| # | Title | Kind | Mechanism | Demo |
| --- | --- | --- | --- | --- |
| 1 | The Mac's 'Find' Blind Spot | no-build | misconception | live test |
| 2 | The Keyboard That Types Too Hard | invention | build_ridiculous | working keyboard physics |
| 3 | The Infinite Loop: Can AI Generate Itself? | invention | ai_strange_task | none (needs a live model; honest) |

Two of the three have a **working prepared demonstration**. The third reports
`demo.available = false` and ships the build prompt and steps — a live model is
required, and the package does not pretend otherwise.

The critic rejected several stronger-on-paper ideas, including a "slowest image
viewer" concept ("passive waiting is not entertainment") and a "drag vs click
race" whose preparation exceeded the constraints. Those rejections are recorded
in `evidence/attempt-*.json`.

---

## 4. Certification

Local isolated stack (`scripts/dev_stack.sh`, database `clipdesk_m014`,
`DEV_AUTH_ENABLED=true`, `EXECUTION_MODE=LOCAL_DIRECT`) seeded with the owner's
**real** ideas and recording preferences (`scripts/mission014_seed_local.py`).

- **Browser captures** (`evidence/screens/`, 10 images): Today (desktop
  light/dark, phone light), the recording coach (desktop/phone), the idea page
  with the assisted-preparation panel, the channel Shelf, the prepared demo
  preview and the demo widget. **Zero console errors.**
- Interactions exercised: Skip face camera, Use voiceover, Make this easier,
  Prepare the demo → preview (HTTP 200, strict CSP), and Simplify (new idea
  created, original preserved).
- **Unit + security: 2,048 passed, 2 skipped** (`tests/unit`, isolated DB);
  new tests in `tests/unit/test_invention_package.py`.
- **TypeScript clean**; production build includes the new routes.

### 4.1 The video

`evidence/demo-video/short.mp4` — 1080×1920, h264+aac, 11.4 s, assembled from a
real browser capture of the prepared keyboard-physics demonstration (title card →
demonstration → end card). It is **engineering demonstration footage**, clearly
labelled, **not owner footage**. The owner has not recorded anything.

---

## 5. Security

No new secret is introduced. The preview is a capability URL derived from the
server session secret; the sandbox holds one static file per idea and nothing
else; the proxy forwards the strict CSP. The exposed GitHub credential remains
the owner's to revoke; it was not read, printed or deleted.

---

## 6. Honest limitations

1. **The owner has not completed a video.** The product now makes every step
   real; the recording itself is a human act.
2. The prepared demo is one self-contained HTML file; it cannot prove a result,
   only show what actually happens.
3. The draft assembly is offered only when footage exists; the render queue was
   not exercised here because no owner footage does.
4. Urdu/mixed narration is accepted as a preference and flows to the writers; no
   translation service is claimed.
5. The owner's real shelf is 211 ideas; the UI certification used a
   representative ten plus one prepared demonstration concept, because the full
   export is large and the deterministic surfaces are data-independent.
