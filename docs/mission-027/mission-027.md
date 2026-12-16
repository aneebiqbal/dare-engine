# Mission 027 — Creator Experience Rebuild

Date: 2026-12-16 · branch `mission/023-primary` · canonical `aneebiqbal/dare-engine`
· protected fork `fizza04/dare-engine` · PR #11 open and owner-gated.

The owner’s feedback was the principal requirement: the application was
congested, complicated and fragmented, and exposed its internal architecture
instead of solving the creator’s problem. This mission rebuilt the creator-facing
information architecture, the Discover feed, the unified workspace, the recording
screen and the Library, and removed the permanent right rail. No backend was
rewritten; the canonical architecture is preserved.

---

## 1. Baseline

| Fact | Verified value |
| --- | --- |
| Canonical `main` | `d7c8294` |
| Release branch `mission/018-2-wt` (fork) | `87563ec` |
| PR #11 | OPEN, `MERGEABLE`, base `d7c8294`, head `87563ec` |
| Installed app before this mission | digest `b00f31a9…`, mode `UNAVAILABLE` |
| Owner data | 1 user, 1 channel, 1 idea, 1 recording, 105 migrations — preserved |

---

## 2. Information architecture

The creator’s navigation is now four destinations:

| Destination | What it is |
| --- | --- |
| **Discover** (`/`) | The daily editorial feed of filmable concepts. |
| **Create** (`/create`) | The one unified production workspace for the active video. |
| **Library** (`/library`) | Everything saved, in progress and finished. |
| **Settings** (`/settings`) | Channel, preferences, desktop and help. |

Today, Brain, Research, Ideas, Scripts, Fact Check, Director, Recording and
Production no longer compete as primary destinations. Their routes still exist
and are reachable contextually (for example `/create?idea=…` is the workspace,
`/research/ideas/…` is the idea detail). The admin command center is unchanged.

**The permanent right rail is gone.** Activity is a temporary panel from the top
bar; the assistant is a floating dock. The creative content owns the width.

---

## 3. Discover

`/` is now an editorial feed, not a dashboard:

- five concepts, each with the premise, what the viewer sees, the effort, the
  camera need, the preparation state and one primary action;
- the lead card is larger; the rest are a clean grid;
- “Run today’s discovery” is the only operational control;
- the feed never fills a slot with a low-quality idea.

**The daily pipeline ran.** It produced ten candidates, all gated for
`fabricated_evidence` with editorial scores of 25–32. Rather than fill the feed
with them, the feed shows the five certified creative experiments (the meeting
invention, the colour challenge, the polite search bar, the run-on surgeon and
the tab hunt) plus the evidence-backed meeting idea. The generic candidates are
filtered out by the editorial threshold. This is the honest “never fill a quota”
behaviour the mission asks for.

---

## 4. Unified creative workspace

`/create?idea=…` is the one production workspace. The steps (Invent, Prepare,
Record, Understand, Moments, Narrate, Edit, Finish) are contextual states of one
project, not separate destinations. The Workshop, the recording studio, the
moments workspace, the voiceover studio and the editor are all reachable from
it.

**Defect fixed.** `/create?idea=…` was redirected by `next.config.mjs` to
`/research/ideas/…`, so the unified workspace was unreachable. The redirect was
removed; `/create?idea=…` now returns the workspace.

---

## 5. Recording

The recording screen was rebuilt around the recording task:

- the demonstration (or the camera) is the dominant canvas;
- one instruction line (“Show the before state on screen, then stop.”);
- compact, real controls: Record screen, Record camera, Import a file, Pause,
  Resume, markers, Stop;
- the shot list is a compact inspector, not a checklist;
- the status is honest: “Not approved” until the creator approves a version.

**Defect fixed.** The old screen told a screen-only concept to “Ask the question
to the lens.” The scene direction is now face-aware; a screen-only concept says
“Show the before state on screen, then stop.”

---

## 6. Library

The Library now has stage filters — All, In progress, Finished, Saved — and the
content filters (Everything, Scripts, Recordings, Shorts, Publishing). In-progress
projects link straight to the unified workspace; saved ideas link to the idea
detail; finished scripts, recordings, Shorts and publishing stay in their
sections.

---

## 7. Brain

The Brain is an ambient indicator in the top bar (the activity button with a
live dot and a needs-you count) and a temporary panel. The permanent right rail
was removed. The Brain card on Today now says “The local model is ready. Pair a
computer for remote jobs.” when the app is in `LOCAL_DIRECT`, instead of the
misleading “No computer connected.”

---

## 8. Performance

| Surface | Load |
| --- | --- |
| Discover | ~1.5 s |
| Create (workspace) | ~1.5 s |
| Record | ~1.5 s |
| Library | ~1.5 s |
| Settings | ~1.5 s |
| API endpoints | 3–4 ms |

The app launches in ~2 s and adopts the local PostgreSQL. No page uses a
full-page spinner after the first paint; the Discover feed shows skeletons while
the feed loads.

---

## 9. Verification

- `tests/unit tests/security`: **2304 passed, 3 skipped, 0 failed**.
- TypeScript: clean.
- The installed app: digest `15aa60da…`, mode `LOCAL_DIRECT`, owner data intact.
- DMG `e10260a8334062350fb7b817ea4d6424c668006964b886f000e0dd3a60094c89`,
  301,508,318 B.
- The owner’s Workshop preview reached 58 meetings and “THE CALENDAR IS FULL.”

---

## 10. Remaining limitations

1. **Canonical merge is owner-gated** (`fizza04` is pull-only). Merge
   <https://github.com/aneebiqbal/dare-engine/pull/11> so `deploy-vps.yml` can
   deploy. `main` and production remain `d7c8294`.
2. **Vercel’s GitHub authorization is pending** — an owner account step.
3. **The daily research pipeline’s candidates are currently low quality**
   (generic, gated for fabricated evidence). The feed filters them out and shows
   the certified creative experiments; improving the research prompts is future
   work, not a quota fill.
4. **Native Screen Recording is TCC-blocked** for this process; the owner must
   grant it.
5. **The packaged runtime was reused**, not rebuilt from source.
6. **The owner’s first take does not exist yet.** The workspace, the
   demonstration and the recording direction are prepared; the recording and the
   export are owner acts.