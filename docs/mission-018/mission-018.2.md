# Mission 018.2 — implementation status

**Date:** 2026-12-13. **Branch:** `mission/018-2-wt` (worktree
`clipdesk-m018-2`), based on `origin/main` `d7c8294`.

## 1. P0 — the work is committed, not sitting in a working tree

The previous session's uncommitted work was committed in small checkpoints:

| Commit | Contents |
| --- | --- |
| `3269d3d` | MIT licence gate, provenance manifest, upstream audit, CI gate, instruction rule |
| `0f0e346` | Glide-derived camera/cursor core (`studio_core.py`, `camera.py`) |
| `86734b2` | Visual styling + canonical plan integration |
| `2408fe8` | Mission 018 report, provenance, ledger |
| `996712b` | Validated editing commands + camera routes |
| `da92db0` | Director intent + one-click composition |

The shared checkout is protected by a pre-commit hook, so the work was committed
from a dedicated worktree. The baseline was re-verified: `origin/main` is
`d7c8294` (Mission 017 production verification), which supersedes the earlier
`97e58b6`.

## 2. Baseline recovered and preserved

Mission 017 (`e73dde6`, `bcc513a`, `97e58b6`, `d7c8294`) is intact: durable
transcription, per-clip voice-over with real sync/ducking, reversible editing
with plan versions and undo, workshop rollback, migrations 0109/0110. Nothing in
Mission 017 was removed or rewritten.

## 3. Implemented in 018.2

- **`api/app/editing.py`** — a typed, validated command layer over `drafts.plan`:
  add/modify/remove zoom, clear zooms, trim, split, reorder, remove, speed,
  caption, style/aspect/background/padding/corner radius, camera settings,
  cursor effects, marks. Ownership, idea identity, revision and range checks;
  transactions are atomic; the input plan is never mutated.
- **Speed** is applied in the renderer (`setpts` + chained `atempo`), and the
  plan's timeline windows account for it.
- **`api/app/director.py`** — `auto_compose` (real telemetry → reversible first
  composition: aspect, graphite background, padding, rounded frame, camera
  regions; no region without clicks) and `parse_intent` (supported requests →
  commands; anything else → `needs_review` with a plain reason).
- **Routes** (ownership enforced by `load_for_viewer`):
  `POST …/camera/suggest`, `POST …/camera/preview`, `POST …/edit`,
  `POST …/director`. Edits record a Mission 017 plan version.

## 4. Verification

- **74 targeted tests pass** (studio core, camera, styling, editing, director,
  draft, licence, transcription). `scripts/check_licenses.py` passes.
- Real renders: camera plan → 1080×1920 MP4; styled plan → 1920×1080 MP4 with
  rounded corners over the background.

## 5. Honest blockers / not done

| Gate | Status |
| --- | --- |
| Native screen recording | **EXTERNALLY BLOCKED** — macOS TCC denies Screen Recording to this process. Camera and microphone capture **do work**. |
| Real cursor telemetry | **EXTERNALLY BLOCKED** (same permission); the data contract and engine are implemented and unit-tested |
| Preview player, timeline, camera editor UI | **NOT DONE** — no `web/` change in this increment |
| Webcam composition, cursor effects rendering | **NOT DONE** |
| AI command UI / Director surface | **PARTIAL** — backend + routes exist; no UI |
| Packaging | **NOT DONE** |
| Three certified videos, independent critic | **NOT DONE** |

No gate is marked VERIFIED from upstream code or synthetic telemetry. Synthetic
telemetry is used only to test the engine; native capture certification is kept
separate.
