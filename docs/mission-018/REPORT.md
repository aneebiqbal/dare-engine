# CLIPDESK MISSION 018 — Native Creative Studio / Recordly integration

**Base:** `97e58b6` (Mission 017 tip, `main`; Mission 018.1 work is uncommitted
on top). **Date:** 2026-12-13.
**Session:** one engineer session, not the full 200-hour programme.

> **Recovery note.** Earlier in this session `main` was `5b0dd4b` (Mission 016)
> and Mission 017 did not appear in the checkout. A `reset` to `origin/main`
> then brought in Mission 017 (`e73dde6`, `bcc513a`, `97e58b6`) and discarded
> uncommitted **tracked** edits. The untracked Mission 018 work survived; the
> `draft.py` integration was re-applied on top of Mission 017 without clobbering
> it. See §9.

---

## 0. Honest scope statement

The mandate is a 200-hour, sixteen-agent programme. This session **does not
claim it**. It delivers the two things that were possible and decisive:

1. **The upstream audit and the licensing gate** (§2, §3) — the gate that
   determines whether any of the remaining 190 hours can reuse Recordly at all.
2. **One license-clean, independently implemented vertical slice** (§5): an
   intelligent-camera engine and a real FFmpeg zoom renderer, integrated into
   Clipdesk's existing canonical editing plan, with tests that render an actual
   zoomed MP4.

Everything else in the mandate is **not built** and is classified honestly in
§6. No gate is marked VERIFIED because upstream implements it.

### The decisive finding

**Recordly is AGPL-3.0. Clipdesk is MIT.** Copying or adapting Recordly (or its
fork `clip-agent`) into Clipdesk creates an AGPL derivative work. The mission's
own rule — "do not silently relicense Clipdesk", "obtain explicit owner
authorization before any project-wide licensing change" — means **no upstream
source can be reused in this product without the owner's decision**. This
session therefore reused **no** upstream code. The camera engine is a clean-room
implementation from the mission specification. See `license-gate.md`.

---

## 1. Baseline recovery (what is actually in the repo)

Verified on `main` at `5b0dd4b`:

| Item | State |
| --- | --- |
| Mission 016 | `docs/mission-016/REPORT.md`; Creative Workshop + unified studio + multi-clip draft + DaVinci interchange |
| Mission 017 | **Exists** at `97e58b6`: durable transcription, per-clip voice-over studio, reversible editing (`docs/mission-017/REPORT.md`). Recovered after the reset. |
| Last verified production | `97e58b6` (Mission 017 tip) |
| Desktop shell | **Tauri 2** (`desktop/`), Rust + local Next.js. Not Electron. |
| Existing capture | `capture_start`/`capture_stop` → FFmpeg `avfoundation`, device `1:0`, no cursor telemetry, no countdown, no picker. |
| Browser capture | `web/components/creator/recording-capture.tsx` → `getDisplayMedia` + `MediaRecorder`. No cursor telemetry. |
| Canonical editing model | `drafts` table, `plan` JSON (`api/app/draft.py`, migration `0106`). Items: `source_id`, `source_start/end`, `timeline_start/end`, `caption`, `narration`. |
| Intelligence | Research, Channel persona, Creative Workshop, Director, recording coach, transcription, moments, story generation, draft renderer, durable worker. |
| UI system | `.claude/skills/clipdesk-ui/SKILL.md` (v5), porcelain/graphite/lime, Bricolage/Geist. |
| License | `LICENSE` = MIT, Copyright (c) 2026 Breakthrough Pulse |

Worktrees: `clipdesk-mission006/007/008` (old missions), one detached agent
worktree. No Mission 017 worktree.

**Integration target:** the existing Tauri shell and the existing `drafts.plan`
model. Per the mandate ("do not create duplicate desktop shells"), **no Electron
shell is added.**

---

## 2. Upstream audit (summary)

Full file-level matrix in `upstream-audit.md`. Both repos were cloned read-only
into an isolated research workspace and pinned:

| Repo | Commit | License |
| --- | --- | --- |
| `webadderallorg/Recordly` | `1b8339c22c6cbff2d4f6f8081fe374706a12bf75` | AGPL-3.0 |
| `DharambirAgrawal/clip-agent` | `703ec66fa8740537aefcd20ff04e1e8b68c9f35f` | AGPL-3.0 (Recordly fork, v1.3.5-beta.2) |

Headline findings:

- Recordly 2.0.0 is an Electron app: Swift ScreenCaptureKit helper (macOS),
  C++ WGC/MediaFoundation helper (Windows), Rust portal-cursor helper (Linux),
  `uiohook-napi` cursor input, FFmpeg export, PixiJS/canvas editor, `.recordly`
  project file, Supabase auth/cloud share.
- **Auto-zoom upstream is click-driven**, not dwell-driven: only explicit
  clicks are used for suggestions (`timeline/cursorInteractionCandidates.ts`);
  clicks are clustered with a 2500 ms merge gap and a 1000 ms lead-in
  (`timeline/zoomSuggestionUtils.ts`). This informed, but was not copied into,
  our engine.
- **Upstream preview/export parity is only partial.** The default modern
  FrameRenderer shares a zoom/camera model, but backgrounds, shadows, captions
  and click effects each have a second implementation, and the native/ffmpeg
  route re-samples zoom and draws no click effects. Parity is a real risk to
  design against, not a property to inherit.
- **clip-agent's MCP server has no path confinement and no ownership check**: it
  accepts absolute project paths and writes anywhere (`projectStore.ts`). Its
  *tool inventory and validation ideas* are worth imitating; its security model
  must not be.
- **Blocked assets:** `public/wallpapers/*` (no licence), community cursor packs
  (GPL-2/3). Permissive: OpenScreen (MIT), Voom (MIT), mediabunny (MPL-2.0),
  Solar Icons (CC BY 4.0), sherpa-onnx (Apache-2.0), OFL fonts.

---

## 3. License gate decision

See `license-gate.md` for the full text and the clause quotes. Decision:

> **No Recordly or clip-agent source is incorporated into Clipdesk.** The
> integration is source-independent (clean-room). Any future direct reuse
> requires the owner's explicit authorization and a project-wide licensing
> decision (AGPL, or a commercial licence from the author).

This is the correct reading of the mandate's own constraints: it forbids
silently relicensing Clipdesk and requires owner authorization. It also says
"if direct reuse cannot be established as compatible… implement independently
achievable work" — which is what §5 does.

---

## 4. Architecture decision

See `architecture-and-plan.md`. In one paragraph:

Keep the **Tauri shell** and the **`drafts.plan` canonical model**. Add an
independent **camera layer** (`api/app/camera.py`) that turns cursor telemetry
into validated, structured zoom regions and renders them with one shared FFmpeg
`zoompan` composition model. Extend `drafts.plan` with an optional
`camera.regions` key (backward compatible). Build a native macOS cursor-telemetry
helper (independent) in a later phase. Never import Electron, `.recordly`
schemas, Recordly assets, or Supabase/cloud/auth.

---

## 5. What was actually built and verified (this session)

### 5.1 `api/app/camera.py` (new, independent, license-clean)

- `normalize_events` — Retina scale, multi-display origin, cropped-region
  normalization; drops out-of-frame samples.
- `suggest_regions` — deterministic dwell + click clustering with a prominence
  threshold, a minimum gap, a maximum region count, and a **frantic-pointer
  rejection** (spatial spread above a threshold is skipped, not chased). Each
  region carries `reason`, `confidence` and `evidence` (§11 of the mandate).
- `clamp_regions` — focus is constrained to `[1/(2z), 1-1/(2z)]` so the
  magnified crop never leaves the frame; zoom capped at 2.5×; windows clamped
  to the media. Non-destructive: nothing is baked into the source.
- `zoom_filtergraph` — one `zoompan` filter built from the region list, with
  smoothstep entry/exit. This is the **single composition model** the preview and
  export both read (parity by construction, not by duplication).

### 5.2 Integration into the canonical plan (`api/app/draft.py`)

- `plan_from_payload` accepts an optional `camera.regions` list and clamps it.
- `assemble` applies the regions to the assembled timeline with `zoompan` before
  captions are burned, and reports `camera_regions` in the metadata.
- Existing plans without `camera` are **unchanged** (backward compatible).

### 5.3 Tests — `tests/unit/test_camera.py` (new)

19 tests pass (`test_camera.py` + `test_draft.py`), including:

- Retina/origin normalization and out-of-frame dropping.
- A stable click cluster produces one region with the right focus, zoom,
  confidence and evidence.
- A frantic pointer sweep produces **no** region (honest stillness).
- Clamping keeps the crop inside the frame and drops too-short/too-weak regions.
- `draft.assemble` with a camera region renders a **real 1080×1920 MP4**, and a
  frame inside the zoom region differs from the overview render while the file
  remains playable.

**Not done:** no UI, no capture integration, no preview renderer, no AI command
layer, no videos, no packaging. See §6.

---

## 6. Acceptance gates (honest classification)

Legend: VERIFIED = exercised in Clipdesk this session or by prior-mission
evidence; PARTIALLY = some real evidence, incomplete; FAILED = not built;
EXTERNALLY BLOCKED = needs the owner/hardware/licence.

| Gate | Status | Note |
| --- | --- | --- |
| A. Upstream source audit | **VERIFIED** | `upstream-audit.md`, pinned commits |
| B. Exact upstream revision pinned | **VERIFIED** | both SHAs above |
| C. License and provenance verified | **VERIFIED** | AGPL conflict identified; no reuse authorized |
| D. Native desktop application launches | **PARTIALLY** | Tauri shell exists (prior missions); not launched this session |
| E. Existing Clipdesk project integration | **PARTIALLY** | `drafts.plan` extended with `camera`; no UI |
| F. Native screen recording | **PARTIALLY** | FFmpeg `avfoundation` capture exists; not exercised this session |
| G. Real cursor telemetry | **FAILED** | not built |
| H. Automatic zoom | **PARTIALLY** | engine + real render tested on synthetic telemetry; not wired to capture |
| I. Manual zoom editing | **FAILED** | no editor UI |
| J. Smooth camera motion | **PARTIALLY** | smoothstep `zoompan` renders; not visually certified |
| K. Cursor effects | **FAILED** | not built |
| L. Webcam composition | **FAILED** | not built |
| M. Frame styling | **FAILED** | not built |
| N. Professional timeline | **FAILED** | existing draft editor is a plain list |
| O. Undo and redo | **FAILED** | not built |
| P. Canonical project persistence | **VERIFIED** | `drafts.plan` is the single source of truth; camera added |
| Q. AI editing commands | **FAILED** | plan payload is the interface; no command layer |
| R. Brain and Director integration | **FAILED** | not built |
| S. Local media storage | **VERIFIED** | existing local driver; no silent upload |
| T. Background processing | **PARTIALLY** | durable worker exists; transcription still in the API process (Mission 016 gate G/H FAILED) |
| U. Audio and captions | **PARTIALLY** | burned captions + SRT exist; no editor/voiceover layer |
| V. Preview/export parity | **FAILED** | export-only zoom; no preview renderer |
| W. Actual MP4 export | **VERIFIED** | `draft.assemble`; camera test renders a real MP4 |
| X. Three real demonstration videos | **FAILED** | not produced this session |
| Y. Independent creative criticism | **FAILED** | not performed |
| Z. Desktop security | **PARTIALLY** | existing Rust confinement; not audited this session |
| AA. Actual macOS packaging | **PARTIALLY** | build path documented; not built this session |
| AB. Existing web application preserved | **VERIFIED** | no `web/` changes |
| AC. Main integration | **FAILED** | not merged |
| AD. Production/desktop release verification | **FAILED** | not deployed |

---

## 7. Required owner decisions (blockers)

1. **Licensing.** Accept clean-room-only (current plan), or authorize a
   project-wide AGPL change / negotiate a commercial Recordly licence. Nothing
   upstream can be copied until this is decided.
2. **Hardware certification.** Screen-recording, microphone and camera
   permissions and a real launch must be exercised on the owner's Mac by a human.
3. **Scope.** The remaining gates (capture telemetry, editor, preview parity,
   packaging, three videos) are the 190 hours. They cannot be honestly completed
   in one session.

## 8. Evidence index

- `docs/mission-018/upstream-audit.md` — file-level reuse matrix.
- `docs/mission-018/license-gate.md` — licence texts, clauses, obligations.
- `docs/mission-018/architecture-and-plan.md` — decision + phased plan.
- `api/app/camera.py`, `api/app/draft.py`, `tests/unit/test_camera.py`.
- Test run: `19 passed` (camera + draft), `16 passed` (camera + interchange + recordings).

---

## 9. Mission 018.1 addendum (2026-12-13)

Owner direction: **keep Clipdesk MIT**, no AGPL import, no commercial licence,
permissive upstream reuse with attribution. See `mit-integration.md`.

**New upstream, independently verified:**

| Repo | Revision | Licence | Use |
| --- | --- | --- | --- |
| `madesh-ops/glide-recorder` | `225b6d88c7940f1cf78a32cf366c487dc660442c` | MIT OR Apache-2.0 | **Adapted** into `api/app/studio_core.py` |
| `getopenscreen/openscreen` | `211cfab73c777d37fb39f1400e1170b10bd1cb71` | MIT | Capture/cursor reference (not imported) |
| `MinhOmega/Capturia` | `8204e3e3cbe302eb8ece972ed1a01027aa99dc6f` | MIT | Compared, not selected |

**Implemented this session:**

- `api/app/studio_core.py` — Glide camera/cursor/easing core (adapted,
  attributed): click clustering, lead-in/hold, span-fitted zoom, cubic easing,
  dead-zone follow, critically damped smoothing, flat preview tracks.
- `api/app/camera.py` — `suggest_regions` now uses that model; `zoom_filtergraph`
  uses the same cubic easing and a configurable transition.
- `api/app/styling.py` — aspect, background (solid/gradient/image), padding,
  rounded corners, blurred background; integrated into `draft.assemble`.
- Provenance: `provenance/upstream-sources.json`, `LICENSES/`, `NOTICE.md`,
  `LICENSE_ALLOWLIST`, `scripts/check_licenses.py`, CI workflow, and the
  enforceable rule in `AGENTS.md` / `CLAUDE.md`.
- Tests: **49 passed** (studio core, camera, styling, draft, licence, and
  Mission 017's `test_transcription_enqueue.py`), plus `test_recordings.py` and
  `test_interchange.py` green.

**Recovery:** the repo was reset to `origin/main` mid-session, which brought in
Mission 017 and discarded the uncommitted `draft.py`/ledger/instruction edits.
The untracked implementation survived; the `draft.py` integration was re-applied
on top of Mission 017's voice-over and plan-version code, and the instruction and
ledger entries were restored. No Mission 017 behaviour was removed.

**Still blocked / not done:** real native capture and cursor telemetry
(macOS TCC denies this process), preview UI, timeline UI, AI commands, worker
media processing, packaging, three certified videos. The vertical-slice table
and next steps are in `mit-integration.md` §4–5.

**Gate changes vs §6:** H (automatic zoom) and J (smooth camera motion) improve
to **PARTIALLY VERIFIED** (Glide-derived engine, unit-tested; not driven by real
telemetry). M (frame styling) improves to **PARTIALLY VERIFIED** (render-tested;
no UI). No gate becomes VERIFIED from upstream code.
