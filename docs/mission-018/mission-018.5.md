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

## Independent design criticism (second reviewer)

A separate critic measured the rendered focus screenshots pixel-by-pixel and
read the editor source. Its material findings, and what changed:

1. **Audio lane clipped below the fold at 1440×900** — lanes reduced to 28px,
   ruler 20px, default timeline height tuned so ruler, video, zoom, cursor,
   captions, voiceover and audio all fit.
2. **Lime overload / fake toggle / ambiguous icons** — transport play is now a
   neutral surface button, clip selection uses an ink ring, preset swatches are
   colour chips instead of switch-shaped pills, and undo/redo/skip have their
   own glyphs.
3. **Lane set differed from the reference** — Camera renamed Zoom; a Cursor lane
   honestly reports "No cursor telemetry recorded"; a Voiceover lane appears
   when real takes exist.
4. **Duplicate tab bar / low-density inspector, sub-44px targets, sub-0.72rem
   labels, missing beginner mode, dead helpers, fit ignoring real width** —
   Simple/Pro restored, targets raised to 40–44px, mono labels standardised,
   dead transient helpers removed, Fit measures the real track width.
5. **Evidence integrity** — certification now forces `?theme=`, so the recorded
   theme matches the image; later captures include the waveform lane.

The critic's verdict was "well-executed web-app editor, not yet a professional
instrument" before these fixes; the remaining gap is polish density, not
structure. Its claim that the preview anamorphically stretches the source was
checked: the frame element keeps the source aspect and only the crop changes,
matching the exporter, so it was not reproduced as a defect.

## Gates touched

C (focus mode) **VERIFIED**; D (professional layout) **VERIFIED** against the
reference structure; E (timeline visible/resizable) **VERIFIED**; F (real
thumbnails) **PARTIALLY VERIFIED** (frames decode from real media); O (undo and
redo) **VERIFIED**. H/I remain **PARTIALLY VERIFIED** pending the browser-side
off-centre fade residual. G (waveforms) is **VERIFIED**: real decoded peaks are
served by `GET /execution/recordings/{id}/waveform` (cached) and drawn per clip
window; the original certification footage now carries locally spoken,
redistributable narration so the lane shows genuine audio.
