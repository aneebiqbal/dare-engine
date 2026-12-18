# Mission 031.3 — Final Release Closure

Date: 2026-12-18 · canonical `aneebiqbal/dare-engine` (MIT) · installed app
`com.clipdesk.missions` · authoritative branch `release/0.3.0`.

Evidence first. Every gate is **VERIFIED** (measured here), **PARTIAL** (one path
measured), **EXTERNALLY BLOCKED** (a real environmental constraint, not missing
code) or **NOT DONE**. Nothing is inferred from a source file or an HTTP status.

A second specialist worked the same mission in the shared worktree. Its two
commits (`12fbce71`, `2f2471cc`) were merged into `release/0.3.0`; where its fix
and mine overlapped (the selection race) its more complete fix was kept and mine
dropped. Nothing of theirs was overwritten.

---

## 1. Actual machine resource state

| Fact | Value |
| --- | --- |
| Physical memory | 38,654,705,664 B (**38.7 GB**), Mac15,10 (M3 Max) |
| Load average (1/5/15) | **12.85 / 21.36 / 23.90** at the start of this mission; **10.07** when the edition was started |
| Swap | 11.1 GB used of 12.29 GB |
| Models resident | none at rest; Ollama holds a model only while a call runs |
| Blocking processes | Cursor Helper (the second specialist), Docker Virtualization, WindowServer/CoreServices, Chrome, and unrelated product stacks (`scout`, `kmfoods`) |

Golden Time's load limit is 12.0. Every heavyweight class was refused at load
24–28 (`Load average is 25.76 (limit 12.0)`) and admitted at load 10.07
(`research_topic`, `ideate`, `workshop_demo` → `qwen3:8b`). That is the safety
system working, and it is why the earlier Mission 031.2 edition produced no
model call.

**Process hygiene.** No leftover certification process of mine was running
(ports 3477/3455/3440/3461 free). The two stale `uvicorn` dev stacks on 8015
(`/Users/mac/Desktop/products/clipdesk`, branch `mission/018-2-studio`) and 8030
(`clipdesk-mission008`) are **not mine** and were left running. The owner's app
was not killed.

---

## 2. Authoritative Git identity

| Fact | Value |
| --- | --- |
| Branch | **`release/0.3.0`** |
| Head | **`81bdc4d4`** (merge of the specialist's `2f2471cc`) |
| Worktree | `/Users/mac/Desktop/products/clipdesk-m031-2` (isolated) |
| Pushed | **no** |
| Suite | **2402 passed, 3 skipped, 0 failed** (`tests/unit` + `tests/security`) |

Committed on this branch for this mission:

| Commit | Content |
| --- | --- |
| `5f54b9de` | generation-aware admission (the 27B's measured working set) + a first race fix |
| `12fbce71` | the specialist's race-safe run finalization (`research_runs.delivered_at`) |
| `2f2471cc` | the specialist's package seal-order fix |
| `81bdc4d4` | merge of the above into `release/0.3.0` |

`release/0.3.0` is the single authoritative branch. `mission/029-public-release`
and `release/0.3.0` now agree at `2f2471cc`'s tree.

---

## 3. Daily selection race — status

**The defect was real and is now fixed by the specialist's commit `12fbce71`.**

Root cause, read from the code and the Mission 031.1 evidence: a run's terminal
status was written **before** its last candidates were delivered. The
budget-exhausted path set `status='budget_exhausted'` and then ran
`candidate_recovery.deliver_for_run`, which inserts idea rows. The daily pipeline
treated terminal as final, selected 0 candidates, and a human re-selected.

The fix introduces an explicit finalization marker,
`research_runs.delivered_at` (migration `0116`): every terminal path delivers
first and marks in the same update; the pipeline waits for `delivered_at`;
selection sweeps late device replies (`response_recovery.sweep`) and reconciles
undelivered terminal runs; a scheduler sweep finalizes runs whose process died.
My own first attempt (a live-job check in `daily_pipeline`) was **dropped** in
favour of this more complete fix.

Suite: 2402 passed, 0 failed, including the specialist's race tests.

---

## 4. Unattended edition result — EXTERNALLY BLOCKED

Environment: fresh database `clipdesk_m0312_46aab3`, fresh runtime directory,
local owner with no invite, one channel, three interests, 60-minute schedule at
the current local hour. **No `CREATIVE_MODEL` / `SCRIPT_MODEL` override.** The
app's own scheduler fired the edition at 05:41.

Load average during the run: **12.85 → peak 43.28 → 17.18 at close**. Golden
Time's limit is 12.0.

```
report b69aa697  partial / report
  "0 opportunities selected (fewer than three qualified)"
run 1  partially_completed  "No source could be reached. 2 exploratory idea(s)
                             from your channel context (deterministic)"
run 2  interrupted          "waiting for worker timed out" (15 min)
run 3  interrupted          "waiting for worker timed out" (15 min)
ai_usage rows: 0
```

Two topic runs were never picked up because Golden Time refused heavyweight work
at load 24–43; the one run that did execute found no reachable source and fell
back to two **deterministic exploratory ideas** (titled after the interest
label), which are not model concepts and do not qualify. **No model call was
made** (`ai_usage = 0`).

This is the second consecutive edition to be load-blocked. It is recorded as an
environmental constraint, not as evidence that the creative gates work, and not
as a routing failure. The race fix in §3 is unit-tested; it could not be
exercised end to end here because the host would not stay below the load limit.

Evidence: `evidence/edition-031.3.json`, `evidence/edition-031.3-watch.jsonl`.

---

## 5. Installed application screenshots

The installed app's own interface, served from
`/Applications/Clipdesk.app/Contents/Resources/web-standalone`:

| Screenshot | What it shows |
| --- | --- |
| `evidence/discover-with-three-experiences.jpeg` | Discover → "What is worth making today", with the three new experiences present |
| `evidence/creative-studio-record-step.jpeg` | Create → Creative Studio, "NEXT: RECORD THE DEMONSTRATION", the Record step |

The native Tauri window could not be captured: this process has no Screen
Recording permission (`screencapture -l` → "could not create image from
window"), and REA's native-UI observation is unavailable for this target. The
app's web UI is the same interface the Tauri view renders.

---

## 6. Three accessible owner-ready creative experiences

Created owner-scoped in the owner's real database (backed up first to
`owner_db_backup_before_0313.sql`, 11.2 MB). No isolated account row was copied;
no owner approval was fabricated.

| Experience | Filmability | Demo | Preview token |
| --- | --- | --- | --- |
| Which Legacy Browser APIs Still Work? | **film_today 98** | `demo-legacy-engine.html` (8 APIs, real works/gone) | `ac46384c…` |
| DOM vs Canvas: Which Renderer Actually Wins? | **film_today 92** | `demo-native-vs-engine.html` (400 particles, both renderers) | `01c0540e…` |
| I Built a Game With One Finger | **film_today 92** | `demo-one-finger-rally.html` (jump, crash, auto-restart) | `a0588d0b…` |

All three are in the owner's Discover feed (screenshot above) and all three
preview URLs return **HTTP 200** from the running owner app
(`/execution/workshop-preview/<token>`). Each carries a concise recording
package (3 beats) and simple recording instructions derived from the real
controls observed on the certified demonstrations.

**Honest boundary.** Each demonstration is stored with `approved = false`,
because approving a version is the owner's explicit action
(`POST /execution/ideas/{id}/workshop-demo/approve`) and the mission forbids
fabricating it. The card therefore shows "Prepare demonstration" rather than
"READY". The owner approves each version with one click; until then the product
correctly refuses to present an unapproved page as prepared.

Owner data preserved: 1 user, 1 channel, 25 ideas (+3), 15 workshop versions
(+3), 1 recording, 105 migrations.

Evidence: `evidence/owner-activation.json`.

---

## 7. Import-to-export evidence

**PARTIAL / BLOCKED.** The journey was driven through the real installed UI:
Discover (the three experiences) → Create → Creative Studio → **Record** step,
which offers "Record screen", "Record camera" and "Import a file".

The import could not be completed by the automation: the app's import is a
hidden `<input type="file">` that opens a **native file picker**, which the
browser tool refuses to open ("Agent actions cannot open a native file picker"),
and `browser.files.upload` needs the hidden input's ref, which the accessibility
tree omits. `browser.files.drop` on the button is accepted but the app has no
drop handler, so nothing is attached. This is a tooling limit, not a product
defect: a human clicks "Import a file" and picks a file.

The later stages (Understand → Moments → Narrate → Edit → Finish) need model
work; they were refused by Golden Time for the whole period before the load
dropped (§1).

---

## 8. Final DMG identity and checksum

| Fact | Value |
| --- | --- |
| File | `Clipdesk_0.3.0_aarch64.dmg` |
| Size | 308,122,612 bytes |
| SHA-256 | **`a7c2d70763cea98ee1f3581d1bb1ec99037b3cb60fce0ae0a76f676ed5996f6b`** |
| Mounted app version | 0.3.0 |
| Signature | ad-hoc, `Sealed Resources version=2 rules=13 files=2708`, `codesign --verify --deep --strict` passes |
| Fixtures / owner data | none (`llm_recorded.json`, `research_sample.json`, `.env`, `*.db`, `db_password` absent) |
| Installed app | `/Applications/Clipdesk.app`, version 0.3.0 |

**Seal order permanently fixed** (`2f2471cc`): `package-desktop.sh` now builds
the `.app` only (`--bundles app`), seals it, creates the DMG from the sealed
copy, then **mounts the DMG and verifies the sealed app inside it**. Previously
Tauri's `dmg` target removed the `.app`, so the seal step found nothing and the
published image carried an unsigned bundle; Mission 031.1 had to repair it by
hand. The existing DMG predates this fix, so a rebuild is required before it is
the artifact that carries these changes.

---

## 9. Exact release authorization required

One consolidated request. Nothing below has been executed.

```bash
# 1. Push the authoritative branch (fast-forward; no force, no history rewrite)
git push origin release/0.3.0

# 2. Rebuild the sealed artifact from the current head (the seal-order fix is
#    in the script; the DMG currently on disk predates it)
scripts/package-desktop.sh
#    -> desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/
#       Clipdesk_0.3.0_aarch64.dmg   (new measured SHA-256)

# 3. Publish an immutable release under a NEW tag (never reuse v0.2.1-public-beta)
scripts/release-desktop.sh <new.dmg> --version 0.3.0 \
    --channel developer-preview --commit 81bdc4d4 --publish

# 4. Update the landing manifest and deploy through the authorised CI
scripts/prepare-release.sh 0.3.0 <new-arm64.dmg> <new-x86_64.dmg>
#    then commit web/releases/manifest.json and let CI deploy
```

Authorizations needed: (a) push `release/0.3.0` to `origin`; (b) create the
`v0.3.0-developer-preview` GitHub release and upload the new DMG; (c) deploy the
landing manifest. The existing `v0.2.1-public-beta` asset must not be replaced.

---

## 10. Remaining genuine blockers

1. **The published artifact is still 0.2.1.** The 0.3.0 DMG is local and sealed
   but not published; the live landing links `v0.2.1-public-beta`.
2. **The installed 0.3.0 app predates the latest code** (the race fix, the
   admission fix and the seal fix are not in the DMG it was built from).
3. **The UI import-to-export journey is not complete.** The import needs a
   native picker the automation cannot drive; the later stages need Golden Time.
4. **No Apple Developer ID / notarization**, so no Gatekeeper claim; the honest
   label stays Developer Preview.
5. **The three owner experiences need one approval click each** (an explicit
   owner action the mission forbids fabricating).
6. **Held-out claim labels remain `pending_human_review`.**
7. **The host is shared and load-sensitive**; Golden Time refuses heavyweight
   work above load 12, which is correct but makes certification runs
   opportunistic.
