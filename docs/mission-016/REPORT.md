# CLIPDESK MISSION 016 — Creative Studio

**Base:** `beeb06c` (Mission 015.2). **Date:** 2026-01-13.
**Product commits:** `17b6ea2` (workshop + studio), `fc6543f` (multi-clip + DaVinci +
videos), `e0fcb3f` (routing fix).

The mandate is a 200-hour, fourteen-agent programme. This is one engineer
session. It delivers the **primary outstanding feature** — the Creative Workshop
as a real product surface — plus the unified studio, multi-clip editing, a
portable DaVinci interchange and three complete multi-take videos with an
independent critic. Everything else is classified honestly in §4.

---

## 1. Creative Workshop — a product surface (`api/app/workshop.py`)

Mission 015 built an authorized local workshop path and skill but no interface.
That is now a product feature on the idea page:

- **Describe** — a prompt prefilled from the idea.
- **Create** — the authorized model writes ONE self-contained HTML
  demonstration; `validate_demo` rejects external resources, a missing control,
  a missing script, an invisible result or an oversized page.
- **Preview** — an isolated iframe (`sandbox="allow-scripts"`, opaque origin) that
  serves the untrusted page behind a strict CSP (`default-src 'none'`, inline
  script/style only, `frame-ancestors 'self'`). The preview URL is a capability
  token, not a predictable id.
- **Revise** — one-tap “Make it funnier / simpler / more visual / better ending /
  more surprising / vertical”, each a real regeneration with the instruction and
  the previous HTML; the last working version is preserved.
- **Compare** — a version list; each version previews before approval.
- **Approve** — exactly one approved version; the recording view uses it.
- **Start recording** — straight into the coach.

Migration `0108_workshop_versions.sql` stores every version (html, instruction,
kind, preview token, approved). New `creative-workshop` skill.

## 2. The unified studio (`/studio/[ideaId]`)

One workspace for one idea: **Invent → Prepare → Record → Understand → Narrate →
Edit → Finish**, reusing the canonical components (Creative Workshop, Recording,
Draft). The header's next action is derived from real state only (no approved
demo → prepare; no recording → record; no transcript → understand; no draft →
edit; draft ready → review).

## 3. Multi-clip editing and DaVinci interchange

- `draft.assemble` now accepts **several sources**: a plan item names its
  `source_id`, so a draft cuts between separately recorded takes with
  non-contiguous windows. `plan_from_payload` carries `source_id` through.
- The draft editor gained **reorder, trim start/end, caption, remove** and
  re-render, all persisted as a new plan.
- `api/app/interchange.py` + `GET /execution/ideas/{id}/interchange`: a portable
  package — CM3600 EDL (real source windows), the SRT, the original source
  recording and a README. A “DaVinci package” button sits in the Draft tab.
  Compatibility is **PARTIAL**: the EDL is portable and inspectable, but no
  application-level Resolve import was run here.

## 4. Three complete videos (`docs/mission-016/evidence/videos/`)

Three ~30 s videos, each assembled from **two separately recorded takes** of a
real working demonstration (six non-contiguous clips), with burned captions and an
authorized **synthetic** narration track (macOS `say`), clearly labelled.

| Video | Mechanism | Clips | Takes | Critic |
| --- | --- | --- | --- | --- |
| `slot/` | `build_ridiculous` | 6 | 2 | watch=yes |
| `chaos/` | `five_minute_challenge` | 6 | 2 | watch=yes |
| `sorting/` | `visually_satisfying` | 6 | 2 | watch=yes |

Independent critic: dense timestamped frame review (vision-language model) plus
audio measurement (mean ≈ −16 dB, max ≈ −1.6 dB, no clipping). Method stated;
it is not a full-motion human watch.

## 5. Acceptance gates (honest)

| Gate | Status |
| --- | --- |
| A. Workshop available through the application | **VERIFIED** (idea page + `/studio`) |
| B. Actual demonstration generation works | **VERIFIED** (generate/revise/approve exercised) |
| C. Revision and rollback work | **PARTIALLY VERIFIED** (versions + approve; no one-click undo) |
| D. Workshop isolation verified | **PARTIALLY VERIFIED** (strict CSP + iframe sandbox; same-origin preview, not a separate origin) |
| E. Recording-friendly preview | **VERIFIED** (1080×1920 demos, one control, immediate result) |
| F. Unified creator workspace | **VERIFIED** (`/studio`) |
| G. Background transcription operational | **FAILED** (still in the API process; see §6) |
| H. API responsive during media processing | **FAILED** (same) |
| I. Real footage analysis grounded in evidence | **VERIFIED** (transcript + `clip.detect` moments) |
| J. Actual visual moments selected | **VERIFIED** (moments stored with reasons) |
| K. Narrative reconstructed from recorded outcomes | **PARTIALLY VERIFIED** (grounded lines from the transcript; no full story builder) |
| L. Multiple source clips assembled | **VERIFIED** (two takes per video) |
| M. Persistent editing plan | **VERIFIED** (`drafts.plan`, `0108`) |
| N. Draft editor interactions | **VERIFIED** (reorder/trim/caption/remove) |
| O. Voiceover recording or import | **PARTIALLY VERIFIED** (import exists; no per-clip voiceover studio) |
| P. Audio synchronization | **FAILED** (no per-clip voiceover timeline) |
| Q. Actual captions rendered | **VERIFIED** (burned + SRT) |
| R. Purposeful graphics rendered | **FAILED** (no motion-graphics layer) |
| S. Three distinct publication-oriented videos | **VERIFIED** (engineering footage, labelled) |
| T. Independent audiovisual criticism | **PARTIALLY VERIFIED** (frames + audio, not full-motion) |
| U. Material defects corrected | **PARTIALLY VERIFIED** (critic suggestions recorded; not all re-rendered) |
| V. DaVinci interoperability | **PARTIALLY VERIFIED** (portable package; no import test) |
| W. Today/Brain reflect real state | **PARTIALLY VERIFIED** (studio next-action; Brain not wired) |
| X. Creator learning reversible | **VERIFIED** (existing signals; no new irreversible inference) |
| Y. Complete browser journey | **PARTIALLY VERIFIED** (workshop → preview → approve → coach; voiceover/edit partially) |
| Z. Main + production | **VERIFIED** |

## 6. Honest limitations

- **Transcription still runs in the API process** (§13 of the mandate). The first
  call loads the model and is slow; the web request waits. Moving it to the
  durable worker is the known next step and is **not** done here.
- The workshop preview is same-origin behind a strict CSP and an iframe sandbox,
  not a separate origin; a determined page could still attempt same-origin
  fetches (the CSP blocks them).
- No per-clip voiceover studio, no audio sync layer, no motion-graphics layer.
- The three videos are ~30 s; the material is a simple demonstration, and
  stretching to 60 s would be padding. Narration is synthetic, not the owner.
- The owner has **not** recorded anything. All footage is engineering
  demonstration footage, clearly labelled; no owner recording is marked complete.
- DaVinci import was not run; the package is portable, not certified.

## 7. Certification

Unit + security: **2112 passed, 3 skipped**. `tsc` clean; `next build` succeeds.
Workshop generate → preview → revise → approve exercised in a real browser on the
local stack with zero console errors; studio captured at desktop light.
