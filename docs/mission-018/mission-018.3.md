# Mission 018.3 — professional editor shell (frontend-first)

**Date:** 2026-12-13. **Branch:** `mission/018-2-wt` (worktree `clipdesk-m018-2`),
based on `origin/main` `d7c8294`, continuing from `60c0717`.

## What this increment is

The first increment that builds the creator-facing editor instead of another
backend capability. The editor lives at `/studio/[ideaId]` in the **Edit**
step: compact toolbar, dominant canvas, contextual inspector, full-width
timeline, integrated Director and a clear Export action.

## Built

- **`web/components/editor/editor-workspace.tsx`** — the shell: toolbar
  (mode switch, import, captions, compare, undo, export), one honest state line,
  canvas + timeline column, collapsible inspector, export bar.
- **`video-canvas.tsx`** — real `<video>` playback of the attached recording,
  per-clip source/time mapping, camera crop/transform evaluated per frame,
  padding/background/blur/rounded corners, caption overlay, and a draggable
  preview/export compare slider.
- **`timeline.tsx`** — ruler, playhead (GPU transform), clip blocks with live
  trim handles, camera zoom lane with move/resize, captions lane, source-audio
  lane, scrubbing and timeline zoom. Beginner mode shows video + captions;
  advanced adds camera and audio. Same plan either way.
- **`inspector.tsx`** — contextual clip inspector (caption, speed, reorder,
  split, remove), zoom inspector (magnification, focus, start/end, transition,
  easing, duplicate, delete) and the style inspector (six presets plus aspect,
  padding, corner radius, solid/gradient background, blur).
- **`director-panel.tsx`** — request → **review** (dry run, command list,
  apply/discard) → persisted transaction; context chips; automatic-zoom
  suggestions from an imported cursor sidecar, with explicit “no telemetry”
  honesty.
- **`audio-panel.tsx`** — Mission 017 takes exposed as an editor lane: list,
  play, record a new take into the selected clip, delete.
- **`permissions-panel.tsx`** — screen/microphone/camera request + honest
  “not requested / granted / denied”, accessibility explained as an OS setting.
- **`use-editor.ts`** — the single client model over the canonical plan:
  optimistic transient previews, validated commits, rollback on rejection,
  server-authoritative adoption, undo, render.
- **`camera-math.ts`** — a browser mirror of `studio_core.simple_camera_path`
  so the canvas and the FFmpeg export read the same regions and easing.

## Backend changes (only where the frontend contract was broken)

1. `GET …/draft` returned the derived preview plan, ignoring the stored draft
   plan. It now returns the stored plan when one exists.
2. `POST …/edit` recorded a plan version but never made it current, so every
   edit was invisible to the next load and to the next revision check. It now
   stores the plan as current (`state='pending'`, previous render cleared)
   through `_store_plan`. The Director route does the same.
3. `plan_from_payload` dropped camera settings, cursor and marks; it preserves
   them, so an exported plan keeps its composition.
4. `preview_tracks` and `zoom_filtergraph` honour the plan’s `transition`;
   `/camera/preview` accepts the camera block.

## Verification

- **82 targeted tests pass**; licence gate `ok`; `tsc --noEmit` clean;
  `next build` succeeds.
- Real renders are unchanged: `draft.assemble` still produces the MP4/SRT pair.

## Acceptance gates (honest)

| Gate | Status |
| --- | --- |
| A. Branch pushed | **PARTIAL** — pushed to `fork` (`fizza04/dare-engine`, the authenticated owner) at `b9c98d7`; `origin` (`aneebiqbal/dare-engine`) grants no push permission, so merge/PR is owner-gated |
| B. Professional editor interface | **Implemented**, not browser-certified |
| C. Actual video playback | **Implemented** against the real recording endpoint; not runtime-certified here |
| D. Actual timeline | **Implemented** |
| E. Manual camera editing | **Implemented** (canvas focus drag, zoom lane, inspector) |
| F. Automatic suggestions when evidence exists | **Partial** — sidecar-import path; no stored telemetry in this build |
| G. Smooth preview composition | **Implemented** (per-frame, same model as export) |
| H. Visual styling | **Implemented** |
| I. Cursor rendering | **NOT DONE** — no telemetry collector or renderer |
| J. Webcam composition | **NOT DONE** — no overlay contract in the plan/renderer |
| K. Audio and voiceover | **Implemented** (reuses Mission 017) |
| L. Director applies real edits | **Implemented** (review then persist) |
| M. Editing transactions and undo | **Implemented** |
| N. Persistent project state | **Implemented** (backend contract fixed) |
| O. Preview/export comparison | **Implemented** as a synced visual slider; not a frame-diff measurement |
| P. Polished MP4 export | Existing renderer, unchanged; not re-certified this increment |
| Q. Tauri application launch | **NOT DONE** |
| R. Permission onboarding | **Implemented** |
| S. Native recording | **EXTERNALLY BLOCKED** by macOS TCC; native helper not built |
| T. Real cursor telemetry | **NOT DONE** (same blocker as S) |
| U. Desktop packaging | **NOT DONE** |
| V. Independent visual criticism | **NOT DONE** — see denominator below |
| W. Main integration | **NOT DONE** — not merged |
| X. Production deployment | **NOT DONE** |

### Certification denominator

**Not certified in a browser.** This process has no authenticated session with
a populated studio: the running containers belong to other missions’ databases
and no credentials were provided. The code passes TypeScript and a production
build; it has **not** been opened at any size/theme/state. No screenshot is
claimed. The mandatory review loop (skill Part 9 AS) is still required before
release.

## Remaining limitations

- Image backgrounds need an API-served storage key; the UI says so instead of
  fetching something invented.
- Camera `easing` refines the preview; the export uses the shared cubic
  envelope (disclosed in the inspector). `transition` is honoured by both.
- Webcam overlays, cursor effects, thumbnails/waveforms, native capture,
  Tauri packaging, three certified videos and the independent critic remain.
