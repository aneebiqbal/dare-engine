# CLIPDESK MISSION 013 — Zero to First Video

**Base:** `73713ef` (Mission 012 tip). **Date:** 2026-12-12.
**Design north star:** `web/app/landing/` and `.claude/skills/clipdesk-ui/SKILL.md` v6.

The mission's objective was one finished video and a repeatable process, not more
ideas. This report is honest about what that means here: the product now leads
with one filmable recommendation and a shot-by-shot recording coach, but the
owner has **not** yet recorded a video. That remains a human action.

---

## 1. What changed

### 1.1 Creator execution intelligence (`api/app/creator_execution.py`, new)

Deterministic, no model calls, unit-tested (`tests/unit/test_creator_execution.py`,
16 tests).

| Capability | Section | Notes |
| --- | --- | --- |
| Recording preferences | §5 | `persona.recording`: mode (beginner/standard/advanced), speaking seconds, camera confidence, face/voiceover/screen/improvisation comfort, available minutes, equipment, editing experience, language (en/ur/mixed), video length, max preparation. Editable per channel. |
| Beginner creator mode | §6 | Clamps the speaking window and preparation budget; prefers short, low-effort, screen-first, no-face work. Advanced modes unchanged. |
| Creative mechanisms | §7 | 15 reusable mechanisms from the brief as data, not titles. |
| Filmability gate | §8 | Score 0–100 plus hard gates: needs gear, heavy explanation, generic packaging, no demonstration. A hard gate makes `future_project`; it can never be averaged away by originality. |
| Recording-first formats | §11 | Show and tell / challenge and reaction / make and reveal, chosen from the concept. |
| Create-first, narrate-later | §12 | Action plan: objective, tools, build-or-try, capture list, moments, optional lines, outcome, conditional branches, ready-to-paste implementation prompt for software prototypes. Stored on the idea; outcome is always "we will see", never invented. |
| Speaking alternatives | §14 | Per line: exact (default), simpler, talking points, say-it-your-way, no narration. Deterministic word replacements only; meaning preserved. |
| Camera-optional approaches | §17 | A–D with honest tradeoffs; switching persists on the idea and regenerates nothing. |
| Simple editing plan | §20 | Clip list: source, duration, spoken line, visual action, essential cut, caption. Plain language. |
| Idea-shelf recovery | §10 | Read-only audit: near-duplicates by vocabulary overlap, immediate-record shortlist (one per duplicate group), difficult ids, simplifications that preserve the original. Nothing deleted or archived. |

### 1.2 API

New router, mounted in `api/app/main.py`:

- `GET /execution/today?channel_id=` — ONE best video today, at most two
  alternatives, why, time/format/camera estimates, future-project sample.
- `GET /execution/ideas/{id}/filmability`, `POST .../refresh`
- `GET /execution/ideas/{id}/alternatives`
- `POST /execution/ideas/{id}/approach`
- `GET /execution/channels/{id}/shelf`
- `POST /execution/feedback`

`GET /production/ideas/{id}/plan` now carries `preferences`, `approaches`,
`recording_profile`, per-scene `alternatives` and `simple_edit`.
`GET /production/ideas/{id}/package` handoff carries `simple_edit`.

Migration `0105_creator_execution.sql`: `video_ideas.filmability`,
`action_plan`, `recording_profile` (advisory; recomputed from script/package).

Script writing reads the recording preferences (`target_seconds` follows
`preferred_video_length`; beginner mode asks for short lines) without changing
the honesty gate or the claim pipeline.

### 1.3 Frontend

- **Today** (`web/components/creator/today.tsx`): an unfinished recording leads;
  otherwise the header states "Make your next video" and the daily pick is the
  first block. Format, prepare/record/edit minutes, camera, first action and the
  decisions (Let's make it / Something easier / Something funnier / No face
  camera / Give me another idea). At most two alternatives; the future-project
  collection is labelled, not offered as today.
- **Recording coach** (`web/components/record-coach.tsx`, `/record/[ideaId]`):
  focus mode with no app chrome (`AppChrome` bare prefix). One shot at a time,
  one line at a time, variant switcher, show/do/complete, practice mode,
  "Show me how", capture approach A–D, progress bar, resume on the same shot.
  Marks persist through the existing checklist.
- **Director** (`web/components/director-workspace.tsx`): a guided simple-steps
  view derived from real production state, with the seven advanced stages one
  tap away.
- **Channel strategy**: editable recording preferences panel.

### 1.4 Skills

`feasibility-check`, `production-planning`, `scriptwriting` and `scene-direction`
SKILL.md files now document the creator-execution gate, the recording-first
extensions, the speaking alternatives and the guided coach, and reference the new
fixtures. No competing registry was added.

### 1.5 Engineering demonstration video

A real file assembled locally by the existing render path from the repo-owned
synthetic stand-in fixture:

- `docs/mission-013/evidence/demo-video/short.mp4` — 1080×1920, h264+aac, 11.2 s,
  1.06 MB. `metadata.json`, `captions.srt`, `thumb.jpg`, `README.md`.
- It is labelled an engineering demonstration, **not** owner footage. No
  copyrighted media; no result invented.

---

## 2. Evidence

- Browser certification at `docs/mission-013/evidence/screens/`: Today, record
  coach, Director guided and channel preferences × desktop 1440×900 and phone
  390×844 × light and dark = 16 captures, zero console errors.
- Interactions exercised in the browser: daily pick decisions (a `funnier`
  signal reached `creative_signals`), approach B persisted
  (`recording_profile`), one scene marked recorded and the coach resumed on shot
  2, preferences saved to the persona, guided Director rendered.
- Unit: **2,041 passed, 2 skipped** (`tests/unit`, isolated DB).
- TypeScript: clean (`tsc --noEmit -p .`). Production build succeeds and includes
  `/record/[ideaId]` (4.47 kB).

---

## 3. Honest limitations

1. **The owner has not completed a video.** The product now makes the first shot
   obvious; the recording itself is a human act this environment cannot perform.
2. **No fresh real-model generation was run on the certification stack** (no
   paired device). Filmability, formats, plans, alternatives and the coach are
   deterministic and were certified against stored scripts; new idea generation
   is unchanged from Mission 012.
3. **The ~200-idea shelf audit is an endpoint, not yet a page.** `GET
   /execution/channels/{id}/shelf` returns duplicates, difficulty and
   simplifications without deleting anything; it is not wired into a surface yet.
4. **Publishing remains manual and unauthorized by default**; the publishing
   package gained the simple edit list but no auto-publish.
5. **Urdu/mixed narration** is accepted as a preference and flows to the writers;
   no translation service is claimed.
6. Production deployment and runtime identity are verified after the CI-gated
   deploy, not from this checkout alone.

---

## 4. Production verification

The CI-gated `Deploy to VPS` shipped `ae32b41` after both CI jobs passed on
`main`:

- `GET /api/healthz/runtime` → `commit ae32b41791f4bfbc31d6d9a53787a8ef15cf086d`,
  `source_digest 0228ab42…3fbdc3`, `execution_mode REMOTE_WORKER`.
- `GET /api/health` → web release `ae32b41`, api release the same full SHA,
  `in_sync: true`. Frontend and backend identities match.
- Deploy log: production was `73713ef`; `current-web` now points at
  `releases/20261212T023109Z-ae32b41`.
- Public pages `/signin`, `/landing`, `/pricing`, `/privacy` all return 200.

## 5. Security
Investigated the "PAT in the remote URL" report. In this checkout the remote URL
is `https://aneebiqbal@github.com/aneebiqbal/dare-engine.git` — username only, no
token. The credential that git actually uses is the macOS keychain item for
`github.com` (account `aneebiqbal`), selected because the repository sets
`credential.helper=osxkeychain`. `.git-credentials` is empty. No secret is tracked
in any file. The credential was not printed, not copied and not deleted; owner
revocation/rotation remains mandatory, after which a `gh auth`-backed credential
should replace it.
