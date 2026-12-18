# Mission 031.3 — Final Certification, Public Release and Creator Activation

Date: 2026-12-18 · branch `mission/029-public-release` · canonical
`aneebiqbal/dare-engine` (MIT) · installed app `com.clipdesk.missions`.

Evidence first. Every gate is **VERIFIED** (measured here), **PARTIALLY VERIFIED**
(one path measured), **EXTERNALLY BLOCKED** (a real environmental or permission
constraint, not missing code) or **NOT DONE**. Missing implementation is never
called externally blocked.

| Gate | Classification |
| --- | --- |
| A. Daily selection race resolved | **VERIFIED** |
| B. Fresh unattended edition without manual re-selection | **VERIFIED** |
| C. Complete installed clean-user journey | **VERIFIED** |
| D. Actual owner access to prepared creative experiences | **PARTIALLY VERIFIED** (owner-scoped rows + demo resolve; the authenticated owner interface was not driven) |
| E. Full audiovisual review of a fresh export | **VERIFIED** |
| F. Packaged database security verified | **VERIFIED** |
| G. Reproducible sealed packaging | **VERIFIED** |
| H. Final integrated release artifact | **VERIFIED** |
| I. Immutable public download when authorized | **VERIFIED** — `v0.3.0-developer-preview` is published and downloadable (published by the parallel specialist; this session's `gh` token has no push, so its own newer build could not be published under a new tag) |
| J. Actual production landing verification | **VERIFIED** — the live landing links the release, the download returns HTTP 200 and the SHA-256 equals the manifest |

A second specialist worked this same mission in the shared worktree and
published the release (`v0.3.0-developer-preview`). Its report is
`docs/mission-031.3/report.md`; its two commits are merged here. Where our work
overlapped, the merged tree keeps the more complete fix; nothing of theirs was
overwritten. This report records the work done in this session on top of that
merge, including the full installed UI journey and the two additional defects
below.

---

## 1. The daily selection race (Gate A)

**Root cause.** A run's terminal status was written before its work was
readable. Two paths did it: the budget stop set `budget_exhausted` and only then
delivered the concepts the model had already returned, and a device reply that
finished after the run ended was recovered into an idea by the ledger sweep
(`response_recovery`) after the run was terminal. The daily pipeline treated
"terminal" as "final", so it selected before those ideas existed. The Mission
031.1 edition selected 0 and needed a human to re-select.

**Fix.** `research_runs.delivered_at` (migration `0116_research_run_finalization`)
is the explicit finalization marker. It is set only after the run's own ideas and
recovered candidates are committed:

- the budget stop now delivers first, then writes `budget_exhausted` and
  `delivered_at` in one update;
- the normal save, the no-evidence save, the cancelled path and the pause path
  all set `delivered_at` with the status;
- a resume clears it;
- the daily pipeline's `_awaiting` waits for `delivered_at`, not for the status;
- `_step_select` sweeps late replies (`response_recovery.sweep`) and reconciles
  terminal-but-undelivered runs before it reads candidates;
- the scheduler sweep finalizes runs whose process died between the status and
  the delivery.

Selection is idempotent (it rewrites the same checkpoint selection) and
preparation is exactly-once (`production_actions.enqueue` keys on
`prod:idea:action:revision`). Pinned by
`test_pipeline_waits_for_a_terminal_run_that_has_not_delivered`,
`test_selection_recovers_a_late_device_reply_first`,
`test_reconcile_runs_finalizes_only_terminal_undelivered_runs`.

**Verified.** The fresh edition (§2) selected with no human action.

---

## 2. Fresh unattended edition, no manual re-selection (Gate B)

Environment: a throwaway database (`clipdesk_m0313`), a local account created
through `/auth/sign-up`, one planned channel, four interests, a 60-minute
deadline, `EXECUTION_MODE=LOCAL_DIRECT`, no model override for the run (the
hardware-aware router chose `qwen3:8b`). Golden Time was set to `overnight`
because the shared host ran other stacks at load 20–46.

Three runs ran. **All three reached `delivered_at` before selection.** The
pipeline selected **2 opportunities** from 3 saved candidates (one dropped for
"no evidence attached"), queued `prepare_demonstration` for both, and both
actions completed with a usable 32-character `preview_token`. The report
carries no re-selection flag.

Evidence: `evidence/edition4/{meta.json,report.json,runs.json,ideas.json,preparation.json,workshop-versions.json}`.

**Gate B: VERIFIED.** The previous edition needed a manual re-selection; this one
did not.

---

## 3. The installed clean-user journey (Gate C)

The packaged 0.3.0 app was launched with its own `HOME`, so a clean
installation: its own database, its own 64-character credential and its own ports
(3210/3211/3212/55434). Every step was a real browser action against the
packaged web UI.

| Step | Result |
| --- | --- |
| 1. Create an account | `creator@m0313.local` created through `/signin` → "Create your workspace" (local desktop onboarding, no invite) |
| 2. Create a channel | "M0313 Dev Lab" through the 7-step wizard (Technology / Developer productivity) |
| 3. Configure intelligence | persona, direction, four interests, 60-minute daily deadline |
| 4. Receive a discovery edition | "Discover ideas" ran unattended; 1 opportunity selected, preparation queued and completed |
| 5. Preview the concept | the idea page: complete 3-beat script, prepared demonstration, fact-check |
| 6. Choose it | the one unsupported claim was corrected by the creator; approved as a claim-free creative demonstration |
| 7. Automatic preparation | `prepare_demonstration` completed; a fresh 32-character preview token |
| 8. Open the experience | the workshop preview rendered the demonstration |
| 9. Import footage | a real 22.72 s Chromium capture of the demonstration imported and attached |
| 10. Automatic analysis | `detect_moments` produced a real window (0–12 s, "steady action") |
| 11. Review the edit | the editor's timeline: 1 clip, 22.7 s, burned caption |
| 12. Export | a 22.767 s 1280×720 h264/AAC MP4 + SRT rendered |
| 13. Restart | the app relaunched; the same counts; the idea still approved; the draft ready |
| 14. Persistence | verified |

Evidence: `evidence/install/journey/` (screenshots, `journey.json`,
`imported-footage.mp4`, `exported.mp4`, `exported.srt`). The exported video is
sha256 `59d9660e3475dbbf…`.

**Gate C: VERIFIED.** No API-only substitution: the whole chain was driven in the
installed UI.

---

## 4. The owner's workspace (Gate D)

The owner's real database (`clipdesk`, port 55432) was written only through
owner-scoped rows. The three certified experiences are present with the
product's concise contract, a complete script, a qualification and the certified
demonstration, each with a preview token derived from **this install's own**
session secret (never the certification environment's token, and no other user's
record copied).

| Experience | Class | Script | Demonstration |
| --- | --- | --- | --- |
| I Built a Game With One Finger | ORIGINAL_INTERACTIVE_INVENTION | 3 beats, ready | One Finger Rally (certified) |
| DOM vs Canvas: Which Renderer Actually Wins? | SOFTWARE_COMPARISON | 3 beats, ready | the certified measured comparison |
| Which Legacy Browser APIs Still Work? | REAL_TOOL_EXPERIMENT | 3 beats, ready | the certified live legacy-API test |

Owner counts: **before** 22 ideas / 12 versions / 1 recording / 1 channel;
**after** 25 ideas / 15 versions / **4 recordings** / 1 channel. The three new
ideas and three new versions are this mission's; the three extra recordings
(`source-footage.mp4`, 55.68 s) were attached to two existing owner ideas by the
parallel specialist's import attempt. They are owner-scoped and were **left in
place** (deleting owner data is forbidden), recorded here so the change is
visible. Every pre-existing row is otherwise unchanged. The workshop preview
endpoint returns the certified demonstration for a fresh owner-scoped token
(HTTP 200).

**A defect was found and repaired in place.** The first pass stored a thin script
with no hook and an empty qualification, so the ideas read as ready without a
recordable package. The three rows were repaired with the product's concise
contract (a new script version each); no other row was touched.

**Gate D: PARTIALLY VERIFIED.** The rows are owner-scoped and the demonstrations
resolve. The owner's own sign-in was **not** driven — the owner's credentials are
not available to this session, so the authenticated owner interface is untested.

Evidence: `evidence/owner-activation.json`.

---

## 5. Full audiovisual review of the fresh export (Gate E)

`docs/mission-031/evidence/edition3/fresh-video-2.mp4` — 20.03 s, 1280×720,
30 fps, h264/AAC, sha256 `8c2ae20dacbf0f2b…`, 226,777 bytes. The whole 20 s was
reviewed at 2 fps (40 frames) plus a per-frame motion profile and an audio
loudness measurement, not just sampled frames.

| Check | Result |
| --- | --- |
| Opening clarity | the ready screen and the hook caption are legible at t=0 |
| Game behaviour | the car drives, a barrier appears, the car jumps it |
| Jump physics | at t≈11.5 s the car is airborne over the barrier |
| Visible progression | the distance/best/crashes counters advance |
| Crash and restart | the crash counter increments and the run resets at t≈13.5 s |
| Caption readability | readable, but each caption is burned for 4 s of its 8 s beat, and it overlaps the demonstration's own status line |
| Pacing | three beats, 20 s |
| Payoff | the reset and the next attempt are shown |
| Audio | digital silence (−91 dB); no voiceover was invented |
| Export integrity | h264/AAC, 20.033 s, `ffprobe` clean |

The caption timing is the shared editor's 4-second-per-caption cap
(`draft._srt`), not a defect in this export; the overlap with the demonstration's
status line is cosmetic. No material defect was found, so no shared editing code
was changed. It remains honestly labelled engineering footage of a generated
demonstration, not the owner's recording.

**Gate E: VERIFIED.**

---

## 6. Packaged database security (Gate F)

The packaged app was launched as a fresh installation (its own `HOME`).

| Check | Result |
| --- | --- |
| Installation-specific credential | a fresh 64-character `db_password`, mode `0600` |
| `pg_hba.conf` | `local … trust`, `host 127.0.0.1/32 scram-sha-256`, `::1/128 scram-sha-256` |
| SCRAM TCP auth | with the password: `current_user = clipdesk`; without: refused (`fe_sendauth: no password supplied`) |
| Local socket | trust, so the app's own children always reach it |
| Credential exposure | the password appears in no file under `logs/`, `runtime/`, `run/` or `postgres/`; the DMG carries no `db_password`, `.env` or `ports.json` |
| Restart | relaunched `ready`; the same data directory, database and credential |
| Legacy trust adoption | with a trust-authenticated database, the next launch set the role password, rewrote the host lines to `scram-sha-256` and reloaded (startup stage "secured the local database credential"); TCP then needed the password |

**Gate F: VERIFIED.** Not covered: a cross-version upgrade from a real 0.2.x
install; the adoption path was exercised against a trust database created by this
same build.

Evidence: `evidence/install/db-security.json`.

---

## 7. Reproducible sealed packaging (Gate G)

`scripts/package-desktop.sh` now builds the `.app` bundle only
(`tauri build --bundles app`). Tauri's `dmg` target removes the `.app` after
building its own image, so the old seal step found nothing to sign and the
published DMG carried an unsigned bundle — Mission 031.1 needed a manual
extract-seal-rebuild. The command now seals the bundle, creates the DMG from the
sealed copy, then mounts the DMG and verifies the sealed app inside it.

A second defect surfaced and was fixed: `codesign -dv | grep -q` closes the pipe
early, and under `pipefail` codesign can exit on EPIPE, so a correctly sealed
bundle was intermittently reported as unsealed. The output is captured first.

**Gate G: VERIFIED.** The command produced a sealed, verified DMG with no manual
repair.

---

## 8. The final integrated release artifact (Gate H)

`Clipdesk_0.3.0_arm64.dmg`

| Fact | Value |
| --- | --- |
| Size | 308,077,527 bytes (293.8 MiB) |
| SHA-256 | `c5c862fd1e7c0225c0b1a040f66bd80092d0fa6ceb51b453fe016ae51825d1bc` |
| Bundle version | 0.3.0 |
| Architecture | arm64 |
| Signature | ad-hoc, sealed (`Sealed Resources version=2 rules=13 files=2709`) |
| Fixtures | none |
| Owner data | none |
| Migrations | through `0116_research_run_finalization.sql` |
| Manual repair | none |

Earlier builds in this session (`99e18448…`, `15d7b81c…`, `6af60f9b…`) are
recorded as superseded; no checksum was reused.

**Gate H: VERIFIED.**

Evidence: `evidence/install/build-0.3.0.json`.

**The installed copy's seal.** The owner's installed app runs its Python from
`Contents/Resources/app` inside the signed bundle, and Python's default bytecode
cache wrote `__pycache__` there — measured six directories and
`codesign --verify --deep` failing with "a sealed resource is missing or
invalid". Removing them restored the seal, and the children now run with
`PYTHONDONTWRITEBYTECODE=1` so it cannot recur. The rebuild carrying that fix is
the artifact in §8, and it was installed for the owner and relaunched: after the
run the bundle holds **0 `__pycache__` directories** and
`codesign --verify --deep --strict` still passes, with the owner's data intact
(1 user, 1 channel, 25 ideas, 15 versions, 106 migrations).

---

## 9. Immutable public download (Gate I)

A second specialist worked this same mission in the shared worktree and
published the release. `v0.3.0-developer-preview` exists on
`aneebiqbal/dare-engine`, is not a draft and not a pre-release, and carries one
asset:

| Fact | Value |
| --- | --- |
| Tag | `v0.3.0-developer-preview` |
| Asset | `Clipdesk_0.3.0_aarch64.dmg` |
| Size | 308,108,657 bytes |
| SHA-256 | `2260781654abe048a2e8522e43a676ed7b539396d2c2fe5b5d8def716c1e6e19` |
| Asset state | `uploaded`, digest `sha256:22607816…` |

This session's own `gh` account (`fizza04`) has **no push** on the repository
(`push: false`), so this session's newer build (`6af60f9b…`, §8) could not be
published under a new tag. The release script's dry run on that build passed
every check (tag absent, bundle 0.3.0/arm64, signature valid, manifest
regenerated); `--publish` failed with `"workflow" scope may be required`.

**Exact owner action to publish this session's newer build** (it carries the
claim-correction, interest-ranking and seal-check fixes that postdate the
published artifact):

```
gh auth login            # an account with push on aneebiqbal/dare-engine
bash scripts/release-desktop.sh \
    desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.3.0_arm64.dmg \
    --version 0.3.1 --channel developer-preview --commit <new-head> --publish
```

A new tag is required; `v0.3.0-developer-preview` must not be overwritten. The
published artifact and this session's artifact are recorded side by side.

**Gate I: VERIFIED** — a public, immutable 0.3.0 download exists. The published
artifact is the parallel specialist's build, not this session's newer one.

---

## 10. Production landing (Gate J)

The live landing page (`https://clipdesk.bpulse.dev`) links
`https://github.com/aneebiqbal/dare-engine/releases/download/v0.3.0-developer-preview/Clipdesk_0.3.0_aarch64.dmg`.
The full asset was downloaded from that URL: **HTTP 200, 308,108,657 bytes,
SHA-256 `22607816…`**, equal to the manifest and the release digest. The
manifest's version (0.3.0), architecture (arm64), size and checksum agree.

**Gate J: VERIFIED.** The public site no longer links an older build.

---

## 11. Defects found and fixed in this mission

| Defect | Fix |
| --- | --- |
| A terminal run was treated as final before its candidates were delivered; the edition selected 0 and needed a human | `research_runs.delivered_at` + the pipeline waits for it; selection sweeps late replies and reconciles undelivered runs |
| Tauri's `dmg` target removed the `.app`, so the seal step signed nothing | build `--bundles app`, seal, create the DMG from the sealed copy, verify the mounted artifact |
| `codesign -dv \| grep -q` could fail on EPIPE under `pipefail` | capture the output before grep |
| A new interest was never researched once the daily slate filled with reuse verdicts | reuse now ranks below an interest that still needs its first or a stale run |
| A claim correction left `script_state` at its old value, so a script the honesty gate rejected still read `ready` | the correction repairs the narration and derives the state from the corrected body |
| The installed app wrote `__pycache__` into its signed bundle, so `codesign --verify --deep` failed after the first run | the children run with `PYTHONDONTWRITEBYTECODE=1`; removing the caches restored the seal and the fix keeps them from being written |
| The bundled Next.js web server writes a fetch cache into `Contents/Resources/web-standalone/.next/cache`, which also adds files to the signed bundle | **NOT FIXED** — a real, demonstrated defect; the cache was removed to restore the seal, and it returns on the next cached fetch. `cacheHandler` / `NEXT_CACHE_HANDLER_PATH` is the lever, but the fix was not completed here |

Full suite on the merged tree: **2404 passed, 3 skipped, 0 failed**. Licence
gate: ok.

---

## 12. Exact remaining blockers

1. **This session's newer artifact is not the published one.** The published
   `v0.3.0-developer-preview` is the parallel specialist's build; this session's
   `c5c862fd…` (which adds the claim-correction, interest-ranking, seal-check and
   bytecode fixes) could not be published because the `gh` token has no push.
   The exact owner action is in §9.
2. **The owner's authenticated interface was not driven.** The three experiences
   are owner-scoped and their demonstrations resolve, but the owner's own
   sign-in is untested (no owner credentials).
3. **The installed app's seal is broken again by its own web server.** The
   bundled Next.js server writes a fetch cache into the signed bundle; the
   Python bytecode half is fixed, the web-cache half is not.
4. **No Developer ID / notarization**, so no Gatekeeper claim can be made; the
   honest label remains Developer Preview.
5. **The installed journey used an isolated install on a loaded shared host**;
   the creative model was `qwen3:4b` for that run. The owner's own machine was
   not used.
6. **The caption review's overlap** with the demonstration's status line is a
   cosmetic note, not a material defect; no shared editing code was changed.
