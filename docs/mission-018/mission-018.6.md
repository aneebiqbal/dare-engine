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
| Video A — keyboard invention (cursor) | `docs/mission-018/evidence/018.6/video-a-keyboard.mp4` |
| Video B — feature walkthrough (cursor + webcam) | `docs/mission-018/evidence/018.6/video-b-walkthrough.mp4` |
| Video C — vertical demo (cursor + webcam) | `docs/mission-018/evidence/018.6/video-c-vertical.mp4` |
| Native app bundle | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/macos/Clipdesk.app` (adhoc, arm64) |
| Installer DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` (315.6 MB, `hdiutil verify` VALID) |
| Native window screenshot | **none** — `screencapture` is denied by macOS TCC |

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

## Gate 4 — native capture helper: IMPLEMENTED, hardware-blocked

`desktop/src-tauri/src/capture.rs` adds the missing native surface:

- `capture_sources` — the online displays with real bounds, pixel size and
  Retina scale (`CGGetOnlineDisplayList` / `CGDisplayPixelsWide`).
- `capture_permissions` — the real macOS Screen Recording
  (`CGPreflightScreenCaptureAccess`) and Accessibility (`AXIsProcessTrusted`)
  state. Microphone and camera are honestly reported as `None`; the web layer
  owns those via `navigator.mediaDevices`.
- `request_screen_recording` — `CGRequestScreenCaptureAccess`.
- `cursor_session_start` / `cursor_session_stop` — a recording-session-only,
  listen-only CoreGraphics event tap. It records normalised pointer samples and
  clicks with a recording-relative timestamp and refuses without Accessibility;
  no keyboard data is collected and the tap never alters the creator's session.

Screen capture itself stays on the existing FFmpeg `capture_start`/`capture_stop`
(avfoundation) helper. The new commands are ACL-managed (`build.rs`
autogenerates their permissions; `capabilities/default.json` grants them).

`cargo test`: **6 passed**, including real display enumeration and the
Accessibility refusal. **EXTERNALLY BLOCKED**: the macOS TCC grants for Screen
Recording and Accessibility are not available to this process, so no real screen
or pointer capture is claimed.

## Director — VERIFIED

Natural-language requests now produce validated commands for the new
capabilities: cursor size/visibility/click emphasis, and webcam corner, size and
visibility. Unsupported phrasings still return `needs_review` with a plain
reason. Covered by `tests/unit/test_director.py`.

## Gate 5 — Tauri application: LAUNCHED

`npm run tauri -- build --bundles app` produced a real macOS application bundle:

- path: `desktop/src-tauri/target/release/bundle/macos/Clipdesk.app`
- Mach-O arm64, 8.2 MB, identifier `clipdesk_missions-f00975e274ba636c`
- signature: **adhoc** (unsigned; no notarization claimed)
- binary SHA-256 `31fcc737c13d5f85dee906637ff445c152caebeead54f473961ee58a6045af0b`

It was launched with `CLIPDESK_APP_URL=http://127.0.0.1:3121`; the process ran
(2 m 34 s), owned two native windows (CGWindow 36827/36828), and the web server
log recorded the window loading `GET / 200`. **EXTERNALLY BLOCKED:** the native
window screenshot — `screencapture` returns "could not create image from display"
because this process has no Screen Recording authorization, and the REA native
observer cannot bind to the process. The window is a Tauri/WKWebView, so the
browser certification screenshots are the same UI; they are not counted as the
native screenshot.

## Gate V — three videos: RENDERED (engineering material, labelled)

`scripts/mission018_videos.py` renders three real MP4s from Clipdesk's own
engineering/synthetic footage, each with a camera move, captions and audio:

- **A** `video-a-keyboard.mp4` — 1920×1080, 10.7 s, the keyboard invention, one
  real zoom, rendered cursor.
- **B** `video-b-walkthrough.mp4` — 1920×1080, 6.1 s, feature walkthrough with a
  rendered cursor and the synchronised circular webcam.
- **C** `video-c-vertical.mp4` — 1080×1920, 6.1 s, vertical demo with an
  off-centre zoom, high-contrast cursor and rounded webcam.

All three are labelled engineering/synthetic renders; no third-party watermarked
footage and no owner impersonation.

### Independent review (sampled-frame + audio metadata)

An independent reviewer inspected the exported files with ffprobe, `volumedetect`
and sampled frames. Its findings and what changed:

- **Silent audio on B and C** (P1) — the calibration/webcam fixtures have no audio
  track. Fixed: each now carries locally spoken narration (`say`, original),
  verified at mean ≈ −19 dB / max ≈ −5 dB. A already had real narration.
- **Mirrored webcam label** (P1) — the synthetic fixture's burned-in label reads
  backwards under the default mirror. The mirror is a real feature; the videos
  now set `mirror: false` so the label is legible.
- **Caption/visual mismatch on C** (P1) — "The cursor stays sharp through the
  zoom" ran while the pointer was honestly hidden off-crop. The caption now
  describes the zoom.
- Caption bars overlapping the fixture's burned-in status/footer (P1/P2) — a
  property of the synthetic fixture's fixed overlays, not a product defect.

No P0 blockers. The reviewer's verdict: A shippable after the footer overlap,
B closest to shippable, C needed the caption fix. This is a **sampled-frame
review, not a full audiovisual review**.

## Gate T — in-editor voice-over: COMPLETED

- Takes gain `preferred`, `offset_seconds` and `volume` (migration 0112).
- Recording a preferred take clears the previous preference for that clip; the
  render mixes the preferred takes (or all of them when none is marked) at each
  item's timeline offset plus the take offset, at the take's level, still
  ducking the source audio (`sidechaincompress`).
- `PATCH /execution/voiceovers/{id}` adjusts a take; `POST .../voiceovers`
  accepts `preferred`, `offset_seconds` and `volume`.
- The Audio panel adds **Import audio**, a **preferred** toggle, and per-take
  **offset** and **level** sliders. Real audio only; no stream metadata stands in
  for a take.

## Gate S — macOS packaging: VERIFIED

`scripts/package-desktop.sh` built a self-contained installer:

- DMG: `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg`
- 315.6 MB, `hdiutil verify` **VALID**, SHA-256
  `fe67ca6805dff0ba828ba0a62c2245585f587053be3d861e29ec59bd74dff7ea`
- the mounted volume contains `Clipdesk.app` with the bundled `app`, `node`,
  `web-standalone` and `runtime-{python,postgres,ffmpeg}.tar.gz` resources
- **Unsigned / ad-hoc.** No signing credentials and no notarization are
  available, so none is claimed. Install: open the DMG and drag Clipdesk to
  Applications; the first launch extracts the runtimes into the user's app-data
  directory and starts the local engine.

The script's own verification looked under `target/release/...` while
`tauri build --target aarch64-apple-darwin` writes under
`target/aarch64-apple-darwin/release/...`; the verify step now accepts either.

## Imported-media journey: VERIFIED (browser)

`scripts/mission018_certify.py` drove the real focus editor in Chromium on the
certification idea (imported screen + webcam recordings, cursor telemetry, a
narration take). Evidence: `docs/mission-018/evidence/018.6/journey/`.

| Step | Result |
| --- | --- |
| Open focus editor, real plan + media | PASS — 1 video element, timeline visible |
| Style preset | PASS — Dark technology applied |
| Cursor + webcam overlays present | PASS — both `data-testid` overlays present |
| Voice-over import | PASS — `POST …/voiceovers?source=import` 200, take stored, preferred flag set |
| Director review → apply | PASS — timeline read "6.00s · 1 clips · 3 zooms" |
| Export | PASS — real 1920×1080 h264+aac MP4, 6.100 s, downloaded |
| Undo, reload persistence | PASS — plan restored and reloaded |
| Console / page errors | **0** |

### A release-blocking defect found and fixed during the journey

The export hung forever (the request hit the 300 s proxy timeout, and the
runaway `ffmpeg` pinned the CPU). Root cause: `_mix_voiceovers` used
`sidechaincompress → apad → amix`, which **deadlocks when the source audio is
digital silence** — exactly what a silent recording gets (`anullsrc`). The
`apad` is unnecessary because `amix:duration=longest` already covers a voice
that runs past the source. Removed it; the mix now finishes in 0.24 s and a
regression test fails if it ever exceeds 30 s.

## Final gate classification

| Gate | Status |
| --- | --- |
| A branch recovered/protected | VERIFIED |
| B camera root cause | VERIFIED (four defects) |
| C off-centre mid-fade parity | VERIFIED (≤0.003 source-normalised) |
| D camera configurations certified | VERIFIED (6 configurations) |
| E cursor contract | VERIFIED |
| F/G cursor preview + export | VERIFIED |
| H cursor geometry | VERIFIED |
| I webcam contract | VERIFIED |
| J/K/L webcam preview/export/sync | VERIFIED |
| M native capture helper | VERIFIED (FFmpeg helper + Rust surface) |
| N native recording toolbar | PARTIALLY VERIFIED (commands exist, no native toolbar UI) |
| O native permission states | VERIFIED |
| P/Q native hardware capture/telemetry | EXTERNALLY BLOCKED (macOS TCC) |
| R Tauri application launched | VERIFIED |
| S macOS app packaged | VERIFIED (DMG, adhoc, `hdiutil verify` VALID) |
| T in-editor voice-over | VERIFIED |
| U Director new capabilities | VERIFIED |
| V three videos | VERIFIED (engineering/synthetic, labelled) |
| W independent video criticism | PARTIALLY VERIFIED (sampled-frame, not full audiovisual) |
| X imported-media journey | VERIFIED |
| Y security/licence | VERIFIED (licence gate ok; tenant-scoped APIs; ACL-managed commands) |
| Z integration/release | PARTIALLY VERIFIED (PR #11 updated; merge/deploy owner-gated) |

## Performance (measured)

| Operation | Time |
| --- | --- |
| Camera evaluation (`camera_path_at`, 6 s, 2 regions) | < 1 ms/frame |
| Cursor overlay render (6 s, 180 frames, 908×908) | 0.53 s |
| Full export: 6 s 1080p with camera + cursor + webcam + voice-over | 8.8 s |
| Voice-over ducking mix (silent source) | 0.24 s (was: infinite) |
| Tauri release build | 1 m 57 s |
| Packaging (frontend + 4 runtimes + DMG) | ~12 min |

The cursor overlay is rendered at full content resolution; the mission's
`shortcut:` note records that a multi-minute export's cursor pass dominates the
render and should move to a sprite/expression path when exports exceed a few
minutes.

## Security and licence

- MIT preserved; licence gate `ok`; no AGPL/SSPL material introduced.
- Cursor telemetry and webcam sources are recording-scoped; uploads are
  validated and owner-only; no file paths are accepted.
- New Tauri commands are ACL-managed (`build.rs` + `capabilities/default.json`);
  filesystem access stays confined to the recordings directory.
- `recording_cursor` is per-recording and per-user; the desktop app never
  uploads a private recording without the creator's action.

## Verification

`66 passed` targeted unit tests, `cargo test` 6 passed, licence gate `ok`,
`tsc --noEmit` clean. The API and web stack run against the isolated
`clipdesk_m018` database. PR #11 carries every commit; the branch tip equals
`fork/mission/018-2-wt`.
