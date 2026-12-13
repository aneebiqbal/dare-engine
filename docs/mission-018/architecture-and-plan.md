# Mission 018 — architecture decision and integration plan

## 1. Decision

**Keep the existing Tauri 2 shell (`desktop/`) and the existing canonical
`drafts.plan` model. Add an independent camera layer. Reuse no Electron, no
`.recordly` schema, no Recordly assets, no cloud/auth.**

Rationale:

- The mandate forbids a duplicate desktop shell. Clipdesk already has a Tauri
  shell that starts the local stack, records with FFmpeg and imports the
  recording into the studio.
- Recordly is Electron + AGPL. Importing it would add a second runtime and
  contaminate the MIT product.
- `drafts.plan` is already the persisted editing plan (Mission 015/016). Adding
  an optional `camera.regions` key keeps **one** source of truth and preserves
  existing projects.

## 2. Integration boundary

```
┌──────────────────────────────────────────────────────────────┐
│ Tauri shell (desktop/) — unchanged shell, new capture helper │
│  webview loads the local Next.js app (127.0.0.1:3100)        │
└───────────────┬──────────────────────────────────────────────┘
                │ Tauri commands (allowlisted, loopback only)
┌───────────────▼──────────────────────────────────────────────┐
│ Local engine: api + worker + postgres (start_stack)          │
│                                                              │
│  api/app/camera.py   ← NEW: telemetry → regions → zoompan    │
│  api/app/draft.py    ← plan.camera.regions + render          │
│  worker/clip/*       ← background transcription/analysis     │
│  drafts.plan         ← CANONICAL editing model               │
└──────────────────────────────────────────────────────────────┘
                │ local media only (no silent upload)
┌───────────────▼──────────────────────────────────────────────┐
│ ~/.clipdesk/storage + ~/.clipdesk/recordings                  │
└──────────────────────────────────────────────────────────────┘
```

**Rules of the boundary:**

- The renderer never chooses a filesystem path; the Rust commands confine writes
  to the recordings directory (existing behaviour).
- The renderer never receives raw telemetry from an untrusted source; telemetry
  is produced by an authorized capture session.
- The browser preview and the export read the **same** `camera.regions` list.

## 3. Component state

| Component | State | Phase |
| --- | --- | --- |
| Tauri shell, local stack, ffmpeg capture | Exists | — |
| Canonical `drafts.plan` | Exists | — |
| Camera decision engine + zoompan renderer | **New, tested** | 1 |
| Browser preview compositor (CSS/canvas zoom) | Not built | 4 |
| Native macOS cursor telemetry helper | Not built | 2 |
| Capture picker (screen/window/area), countdown, pause | Not built | 2 |
| Cursor effects renderer | Not built | 3 |
| Webcam overlay | Not built | 3 |
| Frame styling / backgrounds | Not built | 3 |
| Timeline editor UI | Not built (existing draft list only) | 4 |
| AI editing commands over the plan | Not built | 5 |
| Brain/Director in-editor | Not built | 5 |
| Packaging / signing | Not built | 6 |

## 4. Phased plan

### Phase 1 — camera core (DONE this session)
- `api/app/camera.py`: normalization, suggestions, clamping, `zoompan` filter.
- `draft.plan_from_payload` + `assemble` integration.
- Tests. **Evidence:** 18 passing tests; a real zoomed 1080×1920 MP4.

### Phase 2 — native capture + telemetry (macOS first)
- Independent Swift/ScreenCaptureKit helper or Rust crate, invoked by a new
  Tauri command. Must: enumerate display/window/area, request permissions,
  countdown, pause/resume/stop, and emit a **recording-session-only** cursor
  telemetry sidecar (30 Hz, normalized, paused clock).
- No global input tap; no capture before explicit authorization.
- Store telemetry next to the recording; reference it by stable id.

### Phase 3 — cursor effects, webcam, frame styling
- Build a renderer that consumes the same regions. Reuse the existing
  `worker/clip/layout.py` 9:16 layouts where possible.
- No Recordly assets. Use original or licensed media only.

### Phase 4 — editor UI + preview parity
- Timeline with playhead, scrub, split/trim/reorder, zoom regions, speed,
  captions, webcam, background.
- Preview applies `camera.regions` with the same math as `zoom_filtergraph`.
- **Parity gate:** a rendered export must match a captured preview frame.

### Phase 5 — Director + validated AI commands
- Typed commands over `drafts.plan` (split/trim/move/zoom/background/speed/
  captions/export), each validating ownership, source, range and revision.
- Grouped reversible transactions; preview before apply; no shell/fs access.

### Phase 6 — packaging
- `make desktop`; sign/notarize with owner credentials; document the dev path.

### Phase 7 — certification
- Real owner journey on the authorized isolated project; three videos;
  independent critic; fix and re-render.

## 5. Maintainability without a fork

Because upstream cannot be imported, "upstream maintenance" becomes:

1. **Pinned reference:** the two SHAs in `upstream-audit.md`.
2. **Adaptation manifest:** this document + `upstream-audit.md` list every
   behaviour we re-derived, with the upstream reference and the Clipdesk file.
3. **Clean-room discipline:** reimplementations are written from the mission
   specification and the audit's *facts* (thresholds, schemas, APIs), never from
   upstream expression. Keep audit notes in docs, not code comments that quote
   upstream.
4. **Regression checks:** the Clipdesk test suite is the regression gate; there
   is no upstream merge.
5. **Periodic re-audit:** re-run the audit against a new upstream tag before
   adopting any new idea.

## 6. Security requirements (carry into every phase)

- Context isolation, restricted preload, explicit IPC allowlist, renderer
  sandbox, CSP, navigation lockdown (existing Tauri posture — keep it).
- No Node.js in the renderer; no arbitrary path from the renderer.
- Untrusted Creative Workshop HTML stays behind the strict CSP + iframe sandbox.
- AI commands never reach the filesystem or shell directly.
- Telemetry capture only during an authorized recording session.

## 7. Local-first media

- Raw recordings stay in `~/.clipdesk/recordings`; only project metadata syncs.
- Stable source ids; relink and missing-media recovery; portable project
  packages; optional authorized media sync.
- Never upload a screen recording implicitly.

## 8. Honest blockers

1. **Licence decision** (owner) — closes or opens source reuse.
2. **Native capture + telemetry** (engineering, ~tens of hours) — required for
   gates G/H/J.
3. **Preview renderer** — required for gate V.
4. **Editor UI, AI commands, packaging, three videos** — the bulk of the 200
   hours.
5. **Hardware certification** — a human must grant permissions and launch.
