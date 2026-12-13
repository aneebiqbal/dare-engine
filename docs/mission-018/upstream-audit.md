# Mission 018 — upstream source audit

Read-only audit. Neither upstream repository was modified.

| Repo | Revision | License |
| --- | --- | --- |
| `https://github.com/webadderallorg/Recordly` | `1b8339c22c6cbff2d4f6f8081fe374706a12bf75` (2026-12-13) | AGPL-3.0 |
| `https://github.com/DharambirAgrawal/clip-agent` | `703ec66fa8740537aefcd20ff04e1e8b68c9f35f` | AGPL-3.0 |

Classification legend: **REUSE** (permissive third-party only) · **ADAPT**
(re-derive behaviour clean-room) · **REIMPLEMENT** (design our own) · **KEEP
CLIPDESK** (use the existing equivalent) · **N/A** · **BLOCKED** (licence).

> Because Recordly is AGPL-3.0 and Clipdesk is MIT, **no row below is REUSE of
> Recordly code**. "REUSE" appears only for third-party artefacts that are
> themselves permissive. Every `.ts/.swift/.cpp/.rs` row is a specification
> reference, not a copy source.

---

## 1. Recordly — native capture and cursor telemetry

| Path | What it does | Key ref | Class | Reason |
| --- | --- | --- | --- | --- |
| `electron/native/ScreenCaptureKitRecorder.swift` | macOS SCK capture: shareable content → content filter (display/window/region) → stream; system+mic audio | `startCapture :382`, `sampleHandler :741` | REIMPLEMENT | AGPL; Electron-side helper. Tauri must call SCK independently. |
| `electron/native/ScreenCaptureKitWindowList.swift` | Window enumeration + z-order for the picker | `bounds.ts:22` | REIMPLEMENT | macOS-only, AGPL. |
| `electron/native/wgc-capture/src/*.cpp` | Windows.Graphics.Capture + MediaFoundation H.264 + WASAPI loopback/mic; pause/resume/stop | `main.cpp:500,538-620` | REIMPLEMENT | C++/Win32, AGPL; no Tauri port. |
| `electron/native/portal-cursor/*` (Rust) | Linux XDG Portal/PipeWire capture + cursor telemetry | `telemetry.rs:5` | ADAPT | Only Rust/Tauri-portable native code, still AGPL — clean-room only. |
| `electron/native/NativeCursorMonitor.swift` | CGEvent tap → cursor state + interaction events | `:412-448` | REIMPLEMENT | AGPL; macOS event tap. |
| `electron/ipc/recording/ffmpeg.ts` | Fallback capture args (`avfoundation`/`gdigrab`/`x11grab`) | `:36,69,106` | REIMPLEMENT | Generic FFmpeg knowledge is free; code is AGPL. |
| `electron/ipc/recording/{mac,windows,linuxPortal}.ts` + `handlers/*` | Per-platform start/stop/recovery; pause/resume over stdio | `nativeControls.ts:55,124` | REIMPLEMENT | Electron IPC lifecycle. |
| `electron/countdownController.ts` | 1 s countdown state machine | `:8` | ADAPT | Trivial timing; rewrite. |
| `electron/ipc/recording/audioFilters.ts` | Mic filter chains (adeclip/highpass/afftdn/limiter) | `:11-40` | REUSE | Filter strings are configuration/facts. |
| `electron/ipc/sourceArea.ts` | Area normalization, clamp, even-size snapping | `:9,33` | REIMPLEMENT | Math free; code AGPL. |
| `electron/ipc/cursor/telemetry.ts` | Screen point → `cx/cy∈[0,1]`; 30 Hz sampler; pause/resume clock; JSON sidecar | `:202,291,373,91` | REIMPLEMENT | Core Recordly IP, Electron `screen` API, AGPL. |
| `electron/ipc/constants.ts` | Sample rate/limits (33 ms, 1 h @30 Hz) | `:30-31` | REUSE | Numbers are not copyrightable. |
| `electron/ipc/cursor/interaction.ts` | Click/right/middle/double-click detection (350 ms, 0.04 dist) | `:200,249,262` | REIMPLEMENT | AGPL glue; **uiohook-napi is a separate third-party dep**. |
| `electron/ipc/cursor/{monitor,bounds}.ts` | Native helper stdout parsing; window bounds/z-order | `monitor.ts:25` | REIMPLEMENT | AGPL. |
| `electron/cursorHider.ts` | Windows cursor hide | `:8,33` | REIMPLEMENT | AGPL. |
| `src/components/video-editor/hooks/useCursorTelemetry.ts` | Renderer loads the telemetry sidecar into the timeline | `:29` | KEEP CLIPDESK | The JSON data contract is the reusable part. |
| `src/.../videoPlayback/cursorVisualState.ts`, `cursorPress.ts` | Cursor type/press state | `cursorPress.ts:88` | KEEP CLIPDESK | Clipdesk has its own renderer. |

**Algorithm facts worth keeping (not code):** 30 Hz sampling; explicit click
detection rather than inferred; normalized `cx/cy`; JSON sidecar next to the
recording; pause/resume must pause the media clock.

## 2. Recordly — auto-zoom, cursor effects, composition

| Path | What it does | Key ref | Class | Reason |
| --- | --- | --- | --- | --- |
| `timeline/cursorInteractionCandidates.ts` | Dwell + explicit-click candidates; only `source:"explicit"` is used for suggestions | `:11,70,229` | REIMPLEMENT | AGPL; re-derive the spec. |
| `timeline/zoomSuggestionUtils.ts` | Clicks → zoom regions; 2500 ms merge gap, 1000 ms lead-in, clamp to clip/reserved spans | `:57,59,169,196,294-310` | REIMPLEMENT | Core Recordly IP. |
| `src/.../videoPlayback/zoomRegionUtils.ts` | Envelope timing, connected pans, dominant-region sampling | `:48-89,154-208` | REIMPLEMENT | AGPL. |
| `videoPlayback/{zoomTransform,cameraTransform,zoomTransition,mathUtils}.ts` | Scale/focus transform, spring, easing | `zoomTransform.ts:108` | ADAPT | Pure math; clean-room. |
| `videoPlayback/sceneMotion.ts` | Shared camera target | `:80-222` | ADAPT | Preview + export share it; rebuild once. |
| `lib/exporter/modernFrameMotion.ts` | Export applies the same target | `:44-87` | ADAPT | Confirms the shared-model pattern. |
| `videoPlayback/cursorClickEffects.ts` | Click ripple/burst; two renderers | `:48,62,84` | KEEP CLIPDESK | PixiJS-coupled, AGPL. |
| `videoPlayback/pixiCursorOverlay.ts`, `cameraMotionBlur.ts` | Motion blur, click ring | `:457,507`, `:172` | REIMPLEMENT | AGPL; pure math re-derivable. |
| `cursorAssetRegistry.ts`, `native/SystemCursorAssets.swift` | Cursor art packs | `systemCursorAssets.ts:18` | BLOCKED | Bundled cursor art is AGPL; cannot ship. |
| `assets/cursors/community/*` | GPL-2/3 cursor themes | `THIRD_PARTY_NOTICES.md:151-176` | BLOCKED | Copyleft assets. |
| `public/wallpapers/*` (32 files) | macOS/Windows vendor wallpapers | `src/lib/wallpapers.ts:24-50` | BLOCKED | No licence; presumed all-rights-reserved. |
| `video-editor/webcamOverlay.ts` | Webcam geometry (squircle, margin, zoom-reactive) | `:25-58,102-211` | REIMPLEMENT | AGPL. |
| `lib/exporter/modernFrameWebcam.ts` | Export webcam placement/mirror/crop | `:13,129,146` | ADAPT | Reuse behaviour. |
| `videoPlayback/layoutUtils.ts`, `sceneEffects.ts`, `shadowProfile.ts` | Padded layout, corner radius, effect scaling | `layoutUtils.ts:11,62` | ADAPT | Shared geometry formulas. |
| `lib/exporter/modernFrameBackground.ts`, `modernFrameGeometry.ts` | Export background + mask/shadow | `modernFrameBackground.ts:64-140` | ADAPT | Reimplement with our stack. |
| `lib/exporter/muxer.ts` | mediabunny MP4 mux | `:10,81-207` | REUSE | mediabunny is MPL-2.0, a dependency. |
| `electron/ipc/export/nativeVideo/*` | FFmpeg native export | `layout.ts`, `staticLayout.ts` | REIMPLEMENT | Electron IPC; port concepts. |
| `captionLayout.ts`, `modernFrameCaptions.ts` | Caption layout + burn-in | `:472,639` | ADAPT | Reimplement. |

**Preview/export parity (upstream):** shared only on the default modern
FrameRenderer path. Backgrounds, shadows, captions and click effects each have a
second implementation; the native/FFmpeg route re-samples zoom and draws no click
effects. **Parity is a design requirement, not an inherited property.**

## 3. Recordly — editor, project, IPC, packaging

| Area | Key refs | Class | Reason |
| --- | --- | --- | --- |
| Editor shell / timeline / inspector | `EditorShell.tsx`, `timeline/TimelineEditor.tsx:1`, `settings/*.tsx` | REIMPLEMENT | React/Electron-bound, AGPL. |
| Clip ops | `clipSplit.ts`, `clipTrim.ts`, `clipSpeedChange.ts`, `captionOps.ts`, `cropGeometry.ts` | ADAPT | Pure data transforms; reimplement. |
| Undo/redo | `editorHistory.ts:26,140,190,209` (snapshot stack, max 3000) + `editorHistoryPersistence.ts:31` | ADAPT | Reimplement in our store. |
| Project schema | `projectPersistenceTypes.ts:23-80`; `{version:2, videoPath, editor, history}` | ADAPT | Design our own `.clipdesk` schema; do not read `.recordly`. |
| Atomic save / relink / trash | `atomicSave.ts:315`, `relinkRecording.ts:68`, `trashProjects.ts:12` | REIMPLEMENT | Tauri fs, not Electron. |
| IPC security | `preload.ts:192` (explicit method object), `trustedRenderer.ts:31`, `navigationPolicy.ts:132` | REIMPLEMENT | Tauri IPC/permissions differ; keep the path-confinement posture. |
| Known upstream weaknesses | no renderer CSP; `sandbox` not enabled; 12 register files skip `isTrustedRenderer`; `sendSync` app-settings ungated | — | KEEP CLIPDESK | Do not carry these over. |
| Tests | 464 vitest files + 185 Playwright specs; no Electron-main E2E, preload surface untested | — | KEEP CLIPDESK | — |
| Packaging | `electron-builder.json5`, hardened runtime, notarization scripts, bundled ffmpeg/whisper | — | REIMPLEMENT | Electron Builder; Tauri has its own. |
| **Do not import** | `@supabase/supabase-js`, `register/cloudShare.ts`, `cloudBilling.ts`, `src/components/billing/*`, auth, updater, announcements | — | N/A | Cloud/billing/auth are out of scope. |

## 4. clip-agent — fork provenance and MCP server

- **Provenance:** a rebrand + `mcp-server/` addition on Recordly **v1.3.5-beta.2**
  (upstream is now 2.0.0). `LICENSE.md` is byte-identical to upstream AGPL-3.0.
  No `src/` or `electron/ipc/` changes.
- **MCP tools (16):** `list_projects`, `create_project`, `open_project`,
  `get_media_info`, `detect_silence`, `detect_scene_changes`, `scan_frames`,
  `cut_silence`, `trim_range`, `add_zoom`, `suggest_zooms`, `add_webcam_bubble`,
  `apply_frame_style`, `transcribe_audio`, `add_caption_track`, `render_preview`,
  `export_final`.
- **Persistence:** read-modify-write over a generic `editor` bag, atomic
  temp+rename (`projectStore.ts:43-51`). Zoom uses `zoompan`
  (`zoomRenderer.ts:100-145`).
- **Security:** no path confinement, no ownership check, no auth. Absolute
  project paths are accepted (`projectStore.ts:54-56`) and lead to arbitrary read
 /write and arbitrary ffmpeg output paths. Not shell RCE (fixed argv), but a
  compromised model can write anywhere. **Imitate the tool inventory and
  validation ideas; do not imitate the security model.**
- **Zoom suggestion facts:** dwells 450–2600 ms, move threshold 0.02, cluster gap
  2500 ms, pad 500 ms; explicit clicks/double-click/dropdown/selection.

## 5. Third-party licence inventory

| Component | Licence | Verdict |
| --- | --- | --- |
| OpenScreen (Recordly's origin) | MIT | Reuse with notice |
| Voom share worker | MIT | Reuse with notice |
| mediabunny | MPL-2.0 | Dependency only |
| Solar Icons | CC BY 4.0 | Attribution |
| sherpa-onnx / Parakeet | Apache-2.0 / CC BY 4.0 | Attribution |
| Fonts (DM Sans, Inter, TikTok Sans) | OFL-1.1 | Bundle with licence |
| `uiohook-napi` | see package | Verify before adding |
| FFmpeg / FFprobe binaries | depends on build flags | Verify before bundling |
| Recordly wallpapers, community cursors, cursor art | AGPL / GPL / unknown | **BLOCKED** |
