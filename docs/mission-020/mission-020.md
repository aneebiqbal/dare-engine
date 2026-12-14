# Mission 020 — The Intelligent Creative Partner

Date: 2026-12-14 · Branch: `mission/018-2-wt` · Fork `fizza04/dare-engine` · PR #11
(canonical `aneebiqbal/dare-engine`)

This mission does **not** rebuild the editor, the research engine or the desktop
architecture. It adds the missing creative-intelligence layer on top of the
canonical plan: a **persisted creative treatment** that turns a named format into
concrete, validated plan settings, and a one-click professional composition that
applies the whole treatment as one reversible transaction.

---

## 1. Baseline recovered

| Fact | Value |
| --- | --- |
| Branch tip at start | `e8d0b81` (`mission/018-2-wt`) |
| `fork/mission/018-2-wt` | same SHA, 0 ahead / 0 behind |
| Mission 019 record | `docs/mission-019/mission-019.md` read |
| Packaged runtime repairs | `api/app/media.py`, `scripts/build-ffmpeg-runtime.sh`, `desktop/src-tauri/src/lib.rs` present |
| Owner's uncommitted changes | `docs/mission-018/evidence/018.4*` — preserved, never staged |

The Mission 019 graphics engine (`api/app/graphics.py`), the packaged FFmpeg
runtime and the Tauri shell repairs are untouched and still work; this mission
builds on them.

---

## 2. What shipped

### 2.1 The creative treatment layer (`api/app/treatment.py`, new)

A treatment is a named creative format resolved into the plan settings it
implies. It is **data, not a model hallucination**: every field maps to a value
the renderer already understands, and a format never invents footage or words.

Ten formats (Mission 020 §5): entertaining invention, product demonstration,
technology discovery, visual comparison, creative challenge, software
walkthrough, mini-documentary, educational explanation, before-and-after
transformation, genuine reaction. Each defines the intended viewer experience,
tone, opening strategy, pacing, narration style, caption treatment, graphics
policy, audio treatment, ending, output aspect and canvas style.

Five camera styles (§8), each a **real validated configuration**, not a cosmetic
label:

| Style | Default level | Transition | Easing | Effect |
| --- | --- | --- | --- | --- |
| Subtle | 1.5× | 1.4 s | smoother | fewer, gentler zooms, longer holds |
| Natural | 2.0× | 0.9 s | ease-in-out-cubic | moderate, action-focused |
| Dynamic | 2.4× | 0.5 s | ease-out-cubic | energetic, short holds |
| Presentation | 1.6× | 1.2 s | ease-in-out-quint | stable, readable |
| Manual | — | — | — | no automatic decisions; creator regions kept |

### 2.2 One-click professional composition V3

`treatment.treatment_commands()` resolves a treatment into **one reversible
transaction**: record the treatment on the plan, set the canvas style, set the
camera behaviour, replace automatic zooms with regions derived from the real
cursor telemetry under that camera style, and select the graphics the format
actually calls for. `editing.apply_transaction` keeps ownership, revision and
range checks identical to every other edit.

Intelligent graphics selection (§13) follows the content, not a generic overlay:
a comparison gets `Before` / `After` labels, a challenge gets a real timer, a
discovery or reaction gets a highlight **only where real clicks cluster**, and a
format with no title gets no invented title. A highlight with no telemetry is
omitted rather than placed at an invented point.

Caption treatment is real, not a label: each format carries a caption mode
(`sentence` or `none`) and a font scale, applied with `set_caption_style`.
`none` genuinely skips the caption pass; the scale genuinely changes the burned
font size. Word-level timing needs word timestamps, so a plan that asks for them
without a transcript falls back to sentence lines at render time rather than
inventing timing.

### 2.3 Director interaction (§23)

New natural requests resolve to validated commands: "make this a product demo",
"turn this into a tutorial", "make this more cinematic", "this is a before and
after", "make the graphics more subtle", "make the captions simpler", "zoom into
the important result". A request that needs evidence the recording does not have
(a zoom with no cursor telemetry) is returned as `needs_review` with a plain
reason, never as a fake edit. "Add a timer for this challenge" still adds a timer
graphic; the treatment patterns only fire on a real treatment request.

### 2.4 Real rendered treatment previews (§11)

`GET /execution/treatments` returns the format library.
`POST /execution/ideas/{id}/treatment/preview` renders a **real three-second
sample of the project's own recording** through the treatment's style, graphics
and caption, using the same `styling` / `graphics` / caption code paths as the
export. It is never stored as the draft. The editor's new **Treat** tab shows the
format as a ledger, renders the real preview on selection, lists the exact
changes, and applies them only on approval.

### 2.5 Persistence

The treatment is stored on `drafts.plan` under `treatment` and versioned with the
plan, so it survives undo/redo and is re-attached by `plan_from_payload`. The
draft metadata reports `treatment` and `treatment_label`.

### 2.6 Packaged artifact (rebuilt)

The desktop runtime was rebuilt with the treatment layer inside it.

| Item | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| Size | 299,890,045 B (286.00 MiB) |
| `hdiutil verify` | **VALID** |
| SHA-256 | `3a0880531e54ce7b8f21a0bdb4c9095e4a84b56a5b3c744729da2678eabda377` |
| Bundled code | `Clipdesk.app/Contents/Resources/app/api/app/treatment.py` present |

The DMG bundling step needs `CI=true` on this machine: the create-dmg
AppleScript/Finder step holds the interstitial volume and `hdiutil detach` fails
with `Resource busy`. Under `CI=true` Tauri passes `--skip-jenkins`, which skips
the Finder cosmetic step and bundles cleanly.

---

## 3. Certification

### 3.1 Backend (real)

`tests/unit/test_treatment.py` — 14 tests, all passing. They cover format
normalisation, camera styles as real settings, the reversible transaction,
format-specific graphics selection, the no-title/no-telemetry honesty rules,
manual camera keeping creator regions, Director language, `plan_from_payload`
acceptance, a real `draft.assemble` render with a treatment (metadata +
resolution), and a real preview render asserted from pixels.

Targeted regression sweep: `test_treatment`, `test_director`, `test_draft`,
`test_graphics`, `test_editing`, `test_styling`, `test_camera`, `test_caption`,
`test_caption_editor`, `test_cursor_webcam`, `test_studio_core` — **123 passed**.

`npx tsc --noEmit -p .` (web) — clean. Licence gate — ok.

### 3.1a Real HTTP end-to-end (dev stack, port 8021, local database)

Exercised against the running API with a real admin session and a real idea that
owns a real recording:

| Check | Result |
| --- | --- |
| `GET /execution/treatments` | 10 formats, 5 camera styles, real summaries |
| `POST /director {"treatment":"challenge","dry_run":true}` | `set_treatment`, style, camera, `clear_zooms`, `clear_graphics`, `timer`, `end_card` |
| `POST /director {"text":"make this a product demo"}` | product-demo treatment commands |
| `POST /director {"text":"make the graphics more subtle"}` | `clear_graphics` + title + end card |
| `POST /director {"text":"make the captions simpler"}` | `set_caption_style` sentence 0.9 |
| `POST /director {"text":"add a timer for this challenge"}` | one `add_graphic` timer (not a treatment) |
| `POST /director {"treatment":"walkthrough"}` (apply) | 8 changes persisted; `plan.treatment.format == "walkthrough"`, `caption_style` stored, camera settings applied |
| `POST /treatment/preview {"format":"product_demo"}` | real 3.005 s 1920×1080 MP4 of the project's own recording; a frame at 1 s has 5 581 white title pixels |

### 3.1b Packaged application (the real DMG)

The rebuilt DMG was mounted and launched (ports 3109 / 3111 / 3112, clean runtime
extraction). It served `/desktop` (307) and `/api/health` (200). A real account
was created in the app's own local database and the shipped API was called:

| Check | Result |
| --- | --- |
| `GET /api/execution/treatments` | 200 — 10 formats, 5 camera styles |
| `POST /api/execution/ideas/{id}/director {"treatment":"challenge","dry_run":true}` | 200 — full treatment plan: `set_treatment`, style, camera settings, `clear_zooms`, `clear_graphics`, `timer`, `end_card`, `set_caption_style` |
| `POST …/director {"text":"make this a product demo","dry_run":true}` | 200 — product-demo treatment with title + progress |

The packaged `Clipdesk.app/Contents/Resources/app/api/app/treatment.py` is present
in the bundle.

### 3.2 What was not certified here

- **No native-window screenshot.** macOS TCC still denies Screen Recording, and
  the browser tool is not available in this session, so the Treat tab was not
  captured at 1440×900 / 390×844 in light and dark. The component follows the
  skill tokens and the existing editor patterns; it is **not** claimed as a
  certified surface.
- **No full audiovisual critique** of a treated export.

---

## 4. Gate classification

| Gate | Status | Note |
| --- | --- | --- |
| A. Treatment persisted on the canonical plan | VERIFIED | `drafts.plan.treatment`, versioned, undo/redo safe, `plan_from_payload` |
| B. Ten creative formats | VERIFIED | real properties + real camera style each |
| C. Five camera styles as validated settings | VERIFIED | `suggest_regions` runs under every style |
| D. One-click professional composition V3 | VERIFIED | one reversible transaction; real render |
| E. Intelligent graphics selection | VERIFIED | format-specific; no invented title/target |
| F. Real rendered treatment previews | VERIFIED (backend) | real 3 s render asserted from pixels; UI not screenshot-certified |
| G. Director treatment language | VERIFIED | six new intents over real HTTP + needs_review honesty |
| H. Editor Treat surface | PARTIALLY VERIFIED | code complete, tsc clean; no screenshot certification |
| I. Attention model above the camera engine | PARTIALLY VERIFIED | treatment camera styles; no new visual-attention evidence |
| J. Camera sequencing across the story | PARTIALLY VERIFIED | real settings; no new sequencing pass |
| K. Typography / caption treatment | PARTIALLY VERIFIED | real caption mode + scale; per-line fonts and the worker font path still open |
| L. Pacing, narration comfort, record-first workflow | NOT DONE | out of this session's slice |
| M. Brain as production manager | NOT DONE | out of this session's slice |
| N. Packaged-runtime certification | VERIFIED | rebuilt DMG, `hdiutil verify` VALID, treatment endpoints 200 inside the launched app |

---

## 5. Preserved

MIT licence, Tauri 2 shell, canonical `drafts.plan`, the existing web app,
local-first architecture, durable workers, the Mission 017 transcription/voice-over
sync, plan versions/undo, and the 018.6/019 camera, cursor, webcam, voice-over and
graphics engine. No new dependency was added.

---

## 6. External blockers

- **macOS TCC** denies Screen Recording; no native-window screenshot.
- **Canonical integration**: `origin` push / PR #11 merge remain owner-gated.
- **Signing/notarisation**: no Apple Developer credentials; ad-hoc build.
