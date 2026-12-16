# Mission 024 — Real Creator Beta

Date: 2026-12-16 · branch `mission/023-primary` · canonical `aneebiqbal/dare-engine`
· protected fork `fizza04/dare-engine` · PR #11 open and owner-gated.

This mission closed production, exercised the real creator journey, completed the
native recording surface, reviewed the final videos, added the feedback
workspace, fixed demonstrated friction, and prepared the owner’s first project.
Evidence first; every gate is classified honestly.

---

## 1. Production closure

| Fact | Verified value |
| --- | --- |
| Canonical `main` | `d7c8294` |
| Release branch `mission/018-2-wt` (fork) | `a9229b9` |
| PR #11 | OPEN, `MERGEABLE`, base `d7c8294`, head `a9229b9` |
| CI `accept` | SUCCESS |
| CI `unit` | SUCCESS |
| Licence gate | SUCCESS |
| Vercel | FAILURE — the GitHub authorization for the Vercel project is pending (`vercel.com/git/authorize`), not a code failure |
| Production `/api/health` | `release d7c8294`, `in_sync: true` |
| Owner data | 1 user, 1 recording, 103 migrations — preserved |

The canonical merge is owner-gated (`fizza04` is pull-only). No permission was
bypassed. The release branch carries the Mission 023 work and is ready for the
owner’s merge.

---

## 2. The real creator journey

The journey was exercised in the **real web application** (the same frontend
bundle the installed app serves) against the isolated database, with a real
browser, the real API, the real durable worker and the real media pipeline. The
installed Tauri shell was verified separately (launch, digest, routes); it cannot
be signed in as the owner without touching owner data.

`scripts/mission024_journey.py`, evidence in `evidence/journey/journey.json`:

| Step | Result |
| --- | --- |
| Select idea | the seeded meeting invention |
| Prepare demonstration | approved Workshop version |
| Record / import | a real 24s take uploaded through the real route |
| Brain analysis | `analyse_footage` queued, claimed, done in one attempt |
| Moments | one real window (8.0–20.0s, score 0.733, “rising voice · striking frame”) |
| Opening | two real ranges proposed, the strongest chosen |
| Narration | the transcript lines are available; the voiceover studio records one line at a time |
| Professional edit | the Director proposed 4 changes, applied 7 commands |
| Director revision | a real trim command applied (revision 1) |
| Undo | restored the pre-trim plan (24.033s) |
| Redo | reapplied the trimmed plan (23.233s) |
| Export | a real 23.233s 1920×1080 h264+aac MP4 (4,305,079 B) |
| Reopen | the persisted draft reads back the same duration |

**Defects found and fixed during the journey:**

1. **Undo restored a duplicate and looked like it did nothing.** An edit recorded
   the AI edit and then the creator’s re-render of the same plan; undo picked the
   duplicate. `_plan_signature` now compares what the viewer sees (items, style,
   camera, graphics, cursor, webcam) and skips the duplicate. A test pins it.
2. **A professional edit could not render: “No module named 'numpy'”.** The
   gradient background used numpy, which the API image does not ship. The
   gradient is now PIL-only.
3. **`aspect: "auto"` produced a 1080×1920 portrait canvas** for a landscape
   take, letterboxing it. `apply_style` now receives the source size.
4. **A 1.0 camera region was silently dropped** (`MIN_REGION_ZOOM = 1.2`), so a
   “return to full frame” region never applied and the previous zoom held. A 1.0
   region is now a valid return-to-full-frame.
5. **Migration safety:** Mission 023 added the Workshop outcome columns to
   `0113_production_actions.sql` after some databases had already applied 0113.
   The ledger records the filename, not its contents, so those databases stayed
   without the columns. `0115_workshop_outcome.sql` converges them
   idempotently.

---

## 3. Native recording

The native toolbar is complete: capture source selection, microphone, webcam,
region, countdown, start, pause, resume, stop, cancel, duration, interesting-
moment and camera-focus markers, and import to Studio. The onboarding dialog
shows the real Screen Recording / Microphone / Camera / Accessibility states and
requests them through legitimate macOS authorization; imported-media editing
works without any of them.

**Limit.** This process cannot grant macOS Screen Recording (TCC). The toolbar
and the permission onboarding are implemented and verified by code and UI; the
actual capture and telemetry require the owner’s grant. That is recorded as a
limit, not as a finished capture.

---

## 4. Creative quality — the final videos

An independent reviewer sampled 6 frames per video (18 total) plus the SRT and
metadata. Verdicts: **meeting_multiplier strong**, **search_bar watchable**,
**colour_outlier weak**. The material findings and the corrections:

| Finding | Correction |
| --- | --- |
| The 16:9 crop cut the colour instruction line and the search title/footer | `aspect: auto` now preserves the full source frame |
| The colour target was invisible by rounds 4–5 | 6×6 grid (36 tiles), differences 16→6%, the board painted before the first press |
| The colour results were never shown | the real “All five rounds cleared. Average …” line is on screen |
| The meeting’s left third was dead and “SEND AGAIN” was cropped | a larger email card with attendees; the escalation no longer zooms |
| The “58” counter was not visible | the full frame keeps the header counter |
| The search climax caption contradicted the UI | “Then it sends you an invite anyway.” matches the declined-meeting + invite state |
| The search final frame was cropped | a full-frame hold |

The corrected videos are 29.1s / 33.8s / 29.0s, 1280×800 (the recording’s own
aspect), h264+aac, burned-in captions, synthetic narration. They are labelled
engineering footage.

A second independent 3-frame check confirmed: the meeting counter and full grid
are visible, the colour instruction and the “All five rounds cleared. Average
3.66s per round” line are on screen, and the search title/footer are no longer
clipped. It remains a 3-frame check, not full playback.

---

## 5. Creator feedback workspace

`api/app/feedback.py` + `web/components/feedback-button.tsx`:

- Eight reports: boring, too difficult, don’t know what to record, narration
  unnatural, demonstration not interesting, automatic edit poor, page confusing,
  something broken (plus “something else”).
- Associated with the project (when the route names one), the stage (derived
  from the route) and the exact build (`source_digest` + build label).
- An authorised screenshot can be attached (image only, ≤ 8 MB, owner-scoped).
- **A report never changes the learning model.** It is stored, listed and
  reviewable; the creator decides.
- The button is in the shell, available from every page, hidden in the focus
  editor.

Five unit tests pin the storage, the owner scope, the unknown-code refusal, the
screenshot and the “no preference change” rule.

---

## 6. Personal production assistance

The Brain already prepares independently achievable work and presents one next
action; completion-first scheduling holds autonomous discovery while a video is
unfinished. This mission did not add a second scheduler. The owner’s active
video is the meeting invention; the Brain’s next action is the real next step.

---

## 7. Creator friction fixed

| Surface | Defect | Fix |
| --- | --- | --- |
| Director | a creator saw “Something went wrong — requires one of: director, editor” | the read route is owner-scoped; the staff decisions keep their gate |
| Editor | undo restored a duplicate version | `_plan_signature` skips duplicates |
| Editor | a professional edit failed with “No module named 'numpy'” | PIL-only gradient |
| Editor | `aspect: auto` letterboxed a landscape take | the source size is passed to the styler |
| Camera | a 1.0 region was dropped | `MIN_REGION_ZOOM = 1.0` |
| Workshop | the outcome contract was not visible | an “Outcome contract” card shows payoff, stop, reset, progression and the certification state |
| Everywhere | no way to report a problem | the feedback button |

---

## 8. Packaged runtime

The installed runtime is the version-identical certified Mission 021 bundle:
Python 3.14.6, FFmpeg 7.1.1, PostgreSQL 17.12, Node 24.15.0. The manifest and
licence notices are present. The silent-source voiceover deadlock repair is
untouched. **This is not a fresh source build.**

---

## 9. The owner’s first video

`docs/mission-024/owner-video-package.md` — one working demonstration, five
DO/SHOW/DONE WHEN actions, a real stop condition, optional narration in three
lengths, the prepared treatment, and the path through Today → Record →
Understand → Moments → Edit. Nothing is marked approved, recorded or complete.

---

## 10. Release

- Branch `mission/023-primary` continues from `a9229b9`.
- The release branch `mission/018-2-wt` is fast-forwarded to the final commit.
- PR #11 carries the final commit.
- The updated application is built and installed when the changes justify it.

| Fact | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| DMG size / sha256 | 301,473,900 B · `7089595bbe51059c55a724a669056321541c24adf7447a7bc6313ccf362f6dc7` |
| Installed | `/Applications/Clipdesk.app`, `com.clipdesk.missions` 0.1.0 |
| Installed source digest | `5af1ca2bfea9…` |
| Installed API surface | **438 paths**, including `/feedback` |
| Owner data | 1 user, 1 recording, 105 migrations — preserved |

---

## 11. Gate table

| Gate | Classification | Evidence |
| --- | --- | --- |
| 1. Production closure | EXTERNALLY BLOCKED | PR #11 MERGEABLE, CI green; the canonical merge is owner-gated |
| 2. Installed application journey | PARTIALLY VERIFIED | the full journey in the real web app against the isolated DB; the Tauri shell verified separately |
| 3. Native recording | PARTIALLY VERIFIED | toolbar + onboarding complete; TCC capture not grantable |
| 4. Creative quality | VERIFIED | independent review + corrections |
| 5. Feedback workspace | VERIFIED | API + UI + 5 tests |
| 6. Personal production assistance | VERIFIED | the Brain + completion-first (existing, exercised) |
| 7. Creator friction | VERIFIED | 7 demonstrated defects fixed |
| 8. Packaged runtime | VERIFIED | identities + licences; reused, not rebuilt |
| 9. First owner video | VERIFIED | the package |
| 10. Release | VERIFIED | branch + PR + installed app |

---

## 12. Exact remaining blockers

1. **Canonical merge is owner-gated.** Merge
   <https://github.com/aneebiqbal/dare-engine/pull/11> so `deploy-vps.yml` can
   deploy. `main` and production remain `d7c8294`.
2. **Vercel’s GitHub authorization is pending** — an external account step, not
   a code failure.
3. **Native Screen Recording is TCC-blocked** for this process. The toolbar and
   onboarding are complete; the owner must grant the permission.
4. **The installed Tauri shell was not signed in as a test creator** (that would
   touch owner data). The journey ran in the same frontend against the isolated
   database.
5. **The packaged runtime was reused**, not rebuilt from source.
6. **The owner’s first take does not exist yet.** The videos are engineering
   footage.