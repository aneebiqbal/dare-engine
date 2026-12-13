# Mission 018.1 — MIT-compatible integration

**Date:** 2026-12-13. **Licence direction (owner):** keep Clipdesk MIT; no AGPL
import; no commercial licence; permissive upstream reuse only with attribution.

## 1. Decision

| Question | Decision |
| --- | --- |
| Clipdesk licence | **MIT, unchanged** |
| Recordly / clip-agent source | **Not used** (AGPL-3.0); behavioural reference only |
| OpenScreen Studio | **Not used** (AGPL-3.0) |
| Primary permissive upstream | **Glide** (`madesh-ops/glide-recorder`, MIT OR Apache-2.0), pinned `225b6d88c7940f1cf78a32cf366c487dc660442c` |
| Native capture reference | **OpenScreen** (`getopenscreen/openscreen`, MIT), pinned `211cfab73c777d37fb39f1400e1170b10bd1cb71` — standalone Swift helpers, not yet imported |
| Also reviewed | Capturia (MIT fork of OpenScreen), pinned `8204e3e3cbe302eb8ece972ed1a01027aa99dc6f` — not selected |

Why Glide: it is already the Tauri 2 + Rust architecture, and its
`crates/studio-core` is platform-independent (serde/rayon/png/uuid/dirs only),
with a **single camera contract** (`CameraPath::compute`) used by both preview
and export. Its dependencies are permissive and it bundles no FFmpeg, fonts or
models. Why not OpenScreen's compositor yet: it is MIT but carries LGPL FFmpeg
obligations and a Metal/wgpu `unsafe` thread API that needs a real integration
test; it is the reference for the capture helper.

## 2. What was implemented

### 2.1 `api/app/studio_core.py` — Glide camera/cursor core (adapted)

A Python adaptation of Glide `studio-core` `camera.rs`, `cursor.rs`,
`easing.rs`, `geometry.rs`, `layout.rs`, `preview.rs`:

- `Easing`, `smoothstep`, `smooth_damp`, `Spring`, `SmoothFollow` (6th-order
  critically damped filter).
- `ZoomSettings`, `ZoomSegment`, `generate_segments` (click clustering, merge
  gap, lead-in/hold, span-fitted level, minimum duration).
- `segment_zoom`, `zoom_at`, `camera_path` (dead-zone follow), and
  `simple_camera_path` — the exact model the FFmpeg export implements.
- `CursorTrack`/`CursorPath` (interpolation, smoothing, idle fade), and
  `preview_tracks` (flat per-frame camera/cursor tracks for the browser).

Adapted, not copied: coordinates are normalised to the recorded frame and the
Glide licence texts are vendored. Recorded in
`provenance/upstream-sources.json`.

### 2.2 `api/app/camera.py` — boundary upgraded

`suggest_regions` now uses Glide's click clustering instead of the earlier
dwell heuristic; `zoom_filtergraph` uses Glide's default ease-in-out-cubic and
takes the transition as a parameter. The preview tracks and the export read the
same segment list and the same easing.

### 2.3 `api/app/styling.py` — visual composition (independent)

Aspect ratio (9:16, 16:9, 1:1, 4:5, auto), solid/gradient/image background,
padding, rounded corners (mask + `alphamerge` + `overlay`), blurred-background
option. Geometry is relative to a 1080 px reference canvas. `drafts.plan`
carries an optional `style`; without it the draft is unchanged full-bleed 9:16.

### 2.4 Provenance and licence gate

- `docs/mission-018/provenance/upstream-sources.json` (machine-readable).
- `docs/mission-018/provenance/LICENSES/*` and `NOTICE.md`.
- `LICENSE_ALLOWLIST` (SPDX allowlist).
- `scripts/check_licenses.py` + `.github/workflows/license-check.yml`.
- `AGENTS.md` / `CLAUDE.md` now enforce the rule.

## 3. Evidence

- `tests/unit/test_studio_core.py` — ports of Glide's own unit tests
  (clustering, double-click merge, wide-span level, clamping, rate-independent
  smoothing, monotonic `SmoothFollow`, cursor interpolation, sidecar parsing).
- `tests/unit/test_camera.py` — telemetry normalization, suggestions, clamping,
  filtergraph.
- `tests/unit/test_styling.py` — composition renders and dimensions.
- `tests/unit/test_draft.py` — assembly, voice-over mixing, camera, style,
  preview tracks.
- `tests/unit/test_licenses.py` — gate + manifest.
- **51 passed** across those plus Mission 017's `test_transcription_enqueue.py`.
- Real renders: a camera plan renders a 1080×1920 MP4; a styled plan renders a
  1920×1080 MP4 with rounded corners over the background.

## 4. The vertical slice, honestly

| Step | State |
| --- | --- |
| Launch desktop | Existing Tauri shell; not launched this session |
| Select display | Not built |
| Record real screen | **EXTERNALLY BLOCKED** — macOS TCC denies screen capture to this process (`ffmpeg -f avfoundation` → "Input/output error"; `screencapture` → "could not create image from display"). Needs the owner's Screen Recording permission. **Camera and microphone capture do work** (`ffmpeg -f avfoundation -i "0"` produced a real 1 s MP4; the mic produced a real M4A), so only the screen permission is missing. |
| Real cursor telemetry | **EXTERNALLY BLOCKED** for the same reason; the data contract (Glide `CursorTrack`) is implemented and unit-tested |
| Auto zoom | Implemented and unit-tested; not yet driven by real telemetry |
| Preview | Contract implemented (`preview_tracks`); no UI component yet |
| Styling | Implemented and render-tested |
| Export | Implemented and render-tested (FFmpeg) |

Synthetic telemetry is used only to test the engine; no gate is marked VERIFIED
from synthetic events.

## 5. Next (in dependency order)

1. macOS capture + cursor sidecar (adapt OpenScreen's MIT Swift helpers, or an
   independent CGEventTap/ScreenCaptureKit helper) behind a Tauri command, with
   recording-session-only telemetry and a paused media clock.
2. Browser preview player consuming `preview_tracks` (same segments, same cubic
   easing) — then measure preview/export frames at timestamps.
3. Timeline/editor UI over `drafts.plan`.
4. Typed AI editing commands + Director.
5. Worker media processing; packaging.
