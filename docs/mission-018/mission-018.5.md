# Mission 018.5 — dedicated editor focus mode and professional layout

**Date:** 2026-12-14. **Branch:** `mission/018-2-wt`, continuing from `cf8d121`.
**PR:** https://github.com/aneebiqbal/dare-engine/pull/11

## What changed

- **Dedicated focus route** `/studio/[ideaId]/edit`. `AppShell` detects it and
  removes the global sidebar, activity rail, assistant dock and page padding;
  the editor owns the viewport. `/studio/[ideaId]` now presents one compact step
  row and an "Open the editor" action instead of embedding a second dashboard.
- **Professional workspace layout** matching the owner's reference render:
  compact top toolbar (back, title, saved state, undo/redo, import, captions,
  cinema mode, export), 12-unit left tool strip, dominant central canvas with
  transport directly beneath it (time, skip, play/pause, speed, compare,
  inspector toggle), contextual right inspector, persistent bottom timeline.
- **Resizable panels**: inspector width and timeline height drag handles;
  collapse toggles; cinema/focus playback hides both and restores them.
- **Timeline prominence**: default height raised to 204px so ruler, video,
  camera, captions and audio are all visible at 1440×900; "Fit project" scales
  the whole timeline into view.
- **Real thumbnails**: each clip block decodes three actual frames from its
  source range (respecting speed and reorder) into canvases once; an honest
  "No thumbnail" state appears when a source is unavailable.
- **Redo** through the existing plan-version architecture
  (`POST /draft/redo`), gated on the newest version being an undo. Verified in
  the browser: zoom apply → undo (1→0) → redo (0→1).
- **Original certification footage**: `scripts/mission018_original_footage.py`
  records the repository's own Creative Workshop demonstration (no third-party
  watermark) into a progressive MP4; the seed now uses matching narration.
- **UI skill v8 Part 10** records the creative-tool rules (focus mode, anatomy,
  media truth, density/feedback, preview/export fidelity, evidence).

## Camera parity work

The export pan weight was derived from FFmpeg's `zoom` variable, which does not
track the eased envelope inside x/y the way `z` does; the pan now follows the
same eased progress expression as the zoom. A synthetic fixture with sharp
colour bars proves the export lands exactly on the modelled crop at both the
mid-fade (scale 1.317, focus mapped through the content crop) and the hold
(scale 2.0). The preview clamps the region focus the same way the exporter does
before easing.

Residual: on the gameplay recording the off-centre mid-fade browser comparison
still measures ~61 (centred regions 7.8, off-centre hold 12.9). Export maths is
verified correct on the synthetic fixture, so the residual is in browser-side
composition/sampling and remains **open** rather than claimed.

## Evidence

- `docs/mission-018/evidence/018.5-focus/` — focus mode on original footage,
  light theme, populated (6 clips, Director zoom applied, 0 console errors).
- Original footage generator: `fixtures/original/keyboard-demo.mp4` (ignored by
  git as media; regenerate with the script).

## Verification

**81 targeted unit tests pass**, licence gate `ok`, `tsc --noEmit` clean.
Browser: focus route loads with zero console errors; Director review→apply adds
a zoom; undo/redo round-trips through persisted plan versions.

## Gates touched

C (focus mode) **VERIFIED**; D (professional layout) **VERIFIED** against the
reference structure; E (timeline visible/resizable) **VERIFIED**; F (real
thumbnails) **PARTIALLY VERIFIED** (frames decode from real media); O (undo and
redo) **VERIFIED**. H/I remain **PARTIALLY VERIFIED** pending the browser-side
off-centre fade residual. G (waveforms) still not implemented.
