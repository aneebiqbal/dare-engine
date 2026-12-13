# Mission 018.6 — camera fidelity, cursor, webcam, native capture, release

Status: **in progress.** Gate 1 (browser camera parity) and Gate 2 (cursor) are
implemented and certified in a real browser. Webcam, native capture, packaging
and the video set are not done yet. This file is updated as gates close.

## Evidence first

| Evidence | Path |
| --- | --- |
| Camera calibration fixture (grid, markers, burned-in frame/timestamp) | `fixtures/original/calibration.mp4` |
| Camera geometry matrix (6 configurations, live browser vs exporter model) | `docs/mission-018/evidence/018.6/camera-matrix.json` |
| Camera preview/export frames | `docs/mission-018/evidence/018.6/cal-{preview,export}-*.png` |
| Cursor export (real rendered pointer through the camera) | `docs/mission-018/evidence/018.6/cursor-demo.mp4` |
| Cursor export frame | `docs/mission-018/evidence/018.6/cursor-export-frame.png` |
| Webcam export (synchronised circular overlay) | `docs/mission-018/evidence/018.6/webcam-demo.mp4` |
| Webcam export frame | `docs/mission-018/evidence/018.6/webcam-export-crop.png` |
| Native app screenshot | none — Tauri not launched |
| App bundle / DMG | none |
| Three polished videos | none |

## Gate 1 — browser camera parity: VERIFIED

Root cause was **not** one transform but four, found with a deterministic
calibration fixture and a live-geometry probe (`scripts/mission018_calibration.py`):

1. `regions_for_content` added the cover-crop offset instead of subtracting it.
   A *centred* zoom in a padded 16:9 canvas framed the source centre 0.166
   content-normalised off centre (measured: centre marker at 0.334 instead of
   0.5). This affected the **export**, not just the preview.
2. The preview transform ignored `transform-origin: 50% 50%`, so the preview
   crop was centred near source (0.60, 0.70) instead of (0.35, 0.48).
3. `zoom_filtergraph`'s exit pan ran in the wrong direction: it jumped to the
   centre at the start of the fade-out and panned back to the focus while
   zooming out. The preview retraced correctly.
4. The preview eased and clamped in source space while the exporter eases and
   clamps in **content** space, so portrait/square canvases framed a different
   point. The preview now maps regions through the same content crop and clamps
   there.

Result, live browser crop centre minus the exporter model, over fade-in, hold
and fade-out:

| Configuration | max centre delta | max MAE (0–255) |
| --- | --- | --- |
| 16:9 centred, cubic, zoom 2.0 | 0.000 | 6.9 |
| 16:9 off-centre (0.35,0.40), smoother, zoom 2.0 | 0.001 | 6.7 |
| 16:9 (0.62,0.31), ease-out-cubic, zoom 1.6 | 0.003 | 8.8 |
| 16:9 (0.44,0.68), linear, zoom 2.4 | 0.002 | 5.9 |
| 9:16 off-centre, smoother, zoom 2.0 | 0.001 | 7.5 |
| 1:1 off-centre, smoother, zoom 2.0 | 0.001 | 6.9 |

The browser and exporter now agree to ~0.001 source-normalised (sub-pixel at
1080p) at every measured instant, and the pixel MAE is 5.9–8.8 against a 18
tolerance. `camera.camera_path_at` is the new authoritative rectangle evaluator
shared by the zoom, the cursor overlay and (next) the webcam.

## Gate 2 — cursor: VERIFIED (preview + export)

- **Canonical contract** (`plan.cursor`, version 1): recording-scoped
  `recording_id`, visibility, size, smoothing, click emphasis, ripple duration,
  spotlight, style, and a `baked_in` flag for sources that already show a
  pointer. Older plans stay valid; a legacy `enabled`/pixel `size` block is
  normalised rather than rejected.
- **Telemetry** is a recording sidecar (`recording_cursor` table) with owner
  scope and validated uploads (monotone timestamps, finite coordinates, bounded
  counts). No file paths are accepted. `GET/POST
  /execution/recordings/{id}/cursor`.
- **Assets**: original pointer designs drawn in `cursor_assets.py`
  (standard / minimal / high-contrast). No third-party cursor pack.
- **Preview**: `video-canvas.tsx` draws the pointer through the same camera
  rectangle, hides it when it leaves the crop (never clamps), smooths with the
  configured time constant, and shows click ripples. `cursor-math.ts` mirrors
  the camera.
- **Export**: `cursor_overlay.py` renders an RGBA sequence at the content frame
  rate and composites it after the zoom and before the styled canvas, using the
  same `camera_path_at`. Click emphasis and ripple are rendered; the spotlight
  mask is rendered.
- **Inspector**: enable, size, smoothing, style, click emphasis, ripple,
  spotlight and the baked-in warning, all through `set_cursor_effects`
  transactions (undoable).
- **Timeline**: the Cursor lane draws the real recorded path and says "No cursor
  telemetry recorded" when empty.

Verified: the preview cursor appears at the modelled content position and hides
off-crop with **0 console errors**; the exported MP4 contains the rendered
pointer at the same position (`cursor-demo.mp4`).

## Gate 3 — webcam: VERIFIED (preview + export)

- **Canonical contract** (`plan.webcam`, version 1): an authorized
  `recording_id`, a source window, the timeline start, a sync offset, position,
  size, shape (`circle` | `rounded`), crop, mirror, margin and visibility.
  Older plans without the block are unaffected.
- **Preview**: a real `<video>` overlay inside the content box, synchronised to
  the canonical timeline clock (`source_start + offset + (t − timeline_start)`),
  with the correct shape, mirror, crop and bounds. It is hidden outside its
  range — never frozen or stretched — and can be dragged directly on the canvas.
  Inspector controls: enable, size, shape, mirror, crop, five corner presets and
  drag-to-reposition, all through `set_webcam` transactions.
- **Export**: `webcam.py` crops, mirrors and scales the real webcam recording,
  applies an original PIL shape mask through `alphamerge`, and composites it at
  the block position with an `enable` window matching the timeline range. It is
  composited after the cursor and before the styled canvas.
- Fixture: `scripts/mission018_webcam_fixture.py` generates an original,
  clearly-labelled synthetic webcam clip (no third-party footage).

Verified: the preview overlay sits at the modelled position (115.8 × 65.2 in a
482.7 px content box for size 0.24) and tracks the main clock; the exported MP4
contains the circular overlay at the same position
(`webcam-demo.mp4`). 0 console errors.

## Remaining gates

- Native Tauri capture helper, telemetry collector, permissions, toolbar.
- Tauri launch, macOS packaging, imported-media desktop journey.
- Voiceover take flow, Director operations on the new capabilities.
- Three polished videos, independent audiovisual review, full creator journey.

## Verification

`58 passed` targeted unit tests, licence gate `ok`, `tsc --noEmit` clean. The
API and web stack run against the isolated `clipdesk_m018` database.
