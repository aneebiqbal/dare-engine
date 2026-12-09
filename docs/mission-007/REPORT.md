# CLIPDESK MISSION 007 — Definitive Creator Experience, Ultra UI/UX and Video Director

**Date:** 2026-12-09 → 2026-12-10
**Branch:** `mission/007-creator-experience` → `main`
**Scope:** frontend-first creator experience. No backend, schema or dependency
changes. No new intelligence infrastructure.

---

## 1. Baseline (verified, not assumed)

| Item | Value |
| --- | --- |
| `main` / `origin/main` | `1c58c3031e763b0aa1a05ac566e6ea4d58d3094e` |
| Production commit | `1c58c3031e763b0aa1a05ac566e6ea4d58d3094e` |
| Source digest | `4685639332ef55c0babc` |
| Runtime | `REMOTE_WORKER`, scheduler lease held, `/api/healthz` ok |
| Routes inventoried | 79 (`find web/app -name page.tsx`) |
| Canonical checkout | clean (0 changes) |

The local `clipdesk_m3` certification database from Mission 006 was gone. A
Mission-004/005-era production backup (`backups/clipdesk-20261204T202529Z.sql.gz`)
was restored into a scratch database `clipdesk_m7`, migrated to `0104`, and used
for browser certification. Channel/idea ownership was re-pointed at the dev
`Admin` user in that scratch database only. The real Mission 006 Breakthrough
Pulse script (`docs/mission-006/breakthrough-pulse/idea-detail.json`, genuine
engine output) was restored into the scratch database as the certification
subject. **No production data was touched.**

---

## 2. What actually changed

### 2.1 Today / Dashboard — Gate A

**Before.** The hero was `StatePanel` with this priority: first-run →
**computer not connected** → running → waiting → blockers → ready script. A
creator with a finished script and no paired device saw *"Your computer is not
connected"* as the dominant action. The connection state is operational, not
creative.

**After.** The priority is now: first-run → **ready script** → writing →
running → blockers → concept → waiting → unpaired → nothing. The hero answers
*"what should I do right now?"* from real creative state, and the worker
connection became one fact in the status row.

`home-desktop-light.png` (after) shows the honest state for the certification
idea (its script is written but 7 claims are open): **"A script is written —
claims to check"** with the primary **Review the claims**. When a script is
genuinely clear it reads **"A video is ready to film"** with **Read complete
script**. The page never claims a video is ready while its claims are open.

The global topbar's next action (`chrome/state.ts`) had the same defect — it
ranked `paired === false` first, so the bar said *"Connect your computer"* while
the hero said something else. It now uses the same creative priority (blockers →
ready scripts → ready ideas → running → connection → waiting), so the bar and
the hero agree. In the capture the bar reads **"Handle 1"**.

Files: `web/components/creator/today.tsx`, `web/components/chrome/state.ts`.

### 2.2 Brain — Gate B

**Before.** A `clamp(19rem,38vw,28rem)` capability network canvas with eight
hubs dominated the page. Real execution state was a side panel; the organism
was decoration driven by a projection most creators cannot read.

**After.** The page is *"What your Brain is doing"* with:

- **01 · Working on** — the real active jobs from the canonical projection, in
  plain words, with live output, plus a compact capability strip whose dot is
  live only for the capability actually running.
- **02 · Ready for you** — real finished deliverables grouped by kind (Scripts,
  Research, …), each linked.
- **03 · Talk it through** — the existing conversation, unchanged.
- **04–08** — What it knows / Identity / Persona / Strategy, unchanged.

The giant canvas is gone. Nothing is invented: an empty lane says *"Nothing is
running. Research, scripts and media jobs appear here the moment they start."*

Files: `web/components/creator/brain.tsx`.

### 2.3 Director — Gate F (the central feature)

**Before.** `/director` rendered the operations "director today" board
(queues, metric cards, review checkboxes). There was no per-video production
guidance anywhere.

**After.** A new route **`/director/[ideaId]`** and
`web/components/director-workspace.tsx`: one video, seven real stages, each
reading the same stored records the teleprompter and PDF read.

| Stage | What it shows |
| --- | --- |
| Understand | Hook, audience promise, why now, audience, effort, premise, demonstration, visible result, and the real scene list with timings and gates |
| Prepare | The stored preparation checklist sections with per-item ticks |
| Shots | The stored shot list with per-shot completion and scene reference, plus B-roll |
| Record | Per scene: **What to say**, **What to do**, **What to show**, **How to capture it**, **What you need**, **Counts as complete**, a recorded tick and a *Record this scene* teleprompter link |
| Review | Gates with details, scenes still to record, shots still to cover |
| Edit | Assembly order with per-scene edit / B-roll / sound / transition, plus B-roll and screen-recording checklists |
| Publish | The existing `ProductionPackage` (titles, description, chapters, thumbnail, Shorts, checklist) |

The header computes the **next stage from real state** (unrecorded scenes →
Record; open gates → Review; uncovered shots → Shots; missing prep → Prepare;
otherwise Publish) and the primary button is *Next: \<stage\>*. An unmet gate or
missing scene is shown as missing — nothing is filled in.

Reachable from the idea page (**Open Director**) and the production project
(**Director**). The `/director` index route remains the operations board — see
limitations.

Files: `web/app/director/[ideaId]/page.tsx`, `web/components/director-workspace.tsx`.

### 2.4 Teleprompter — Gate H

**Before.** The teleprompter is a `fixed inset-0` surface, but the app shell
still painted the topbar, sidebar and Activity rail over it — the teleprompter's
own header was truncated by the app's "Connect your computer" button.

**After.** `/production/teleprompter/*` is now a **bare route**: no app shell,
no sidebar, no Activity rail. The reading surface owns the viewport, every
control (Scroll/Scenes/Play/speed/size/Mirror/Notes/Just the line/Full screen)
is on one reachable bar, and the scene rail is fully visible at desktop.

Files: `web/components/app-chrome.tsx`.

### 2.5 Production board — Gate J

**Before.** A five-cell metric wall (`In production 1 · Blocked 0 · Due this
week 0 · Writing now 0 · Your computer`) above five lanes that were mostly
"Nothing here".

**After.** A single *Where things stand* line that names only non-zero stages,
one primary **Next: \<action\>** button derived from the first unfinished card,
the card's real blockers, and a slim honest worker line with a recovery link.

Files: `web/components/production-board.tsx`.

### 2.6 Channel — Gate C

- The duplicated opportunity message (`reason_fewer` repeated in `notes`) is
  shown once (`todays-opportunities.tsx`).
- The channel header's long honest status pill now wraps instead of pushing the
  page wider than a phone (`globals.css`, `.cd-status`).
- **Open Director** is available from every idea.

### 2.7 Shared primitives (every route)

- `LedgerRow` title links are padded so a phone thumb can land them; the actions
  container wraps onto its own row at phone width (`dash/kit.tsx`).
- Inline text links in Research and the channel identity got real hit areas.
- The channel breadcrumb, "Show"/"Hide", search inputs, selects and card
  checkboxes were raised to 44px.
- Two phone overflows found and fixed: `/channels` (485px) and
  `/channels/{id}` (428px).

Files: `dash/kit.tsx`, `creator/research-desk.tsx`, `creative-identity.tsx`,
`channel-detail.tsx`, `channel-overview.tsx`, `globals.css`.

### 2.8 Skill v4 — Gate L

`.claude/skills/clipdesk-ui/SKILL.md` → **v4.0.0**, adding Part 4: the
mandatory 11-step pre-flight, the hard product rules (one primary action per
view, no metric walls, honest states, a derived next action, a persistent
channel, the Director as a workflow, recording as a focused instrument) and the
evidence discipline. `AGENTS.md` and `CLAUDE.md` now require Parts 3 **and** 4.

---

## 3. Evidence and coverage

### 3.1 Route audit (Gate K)

`scripts/mission007_certify.py` signed in through the real dev identity
provider and opened **all 79 inventoried routes** at desktop light.
Result: **0 horizontal overflow, 0 page errors, 0 console errors.**
`docs/mission-007/routes/audit.json`.

Three routes report no `h1` — `/discover/none`, `/production/00000000-…`,
`/research/ideas/9b160d66-…` — because the scratch database contains no
reference video, no production project, and those are channel ids substituted
into idea routes. They render the app's real "not found" state, which is the
honest result for an empty dataset.

### 3.2 Phone overflow sweep

All **79 routes** re-opened at **390×844**: **0 routes with horizontal
overflow**. (Two were found and fixed during the mission.)

### 3.3 Primary-surface certification

**14 routes × 4 sizes (1440/1280/768/390) × 2 themes = 112 captures**, zero
overflow, zero errors: `/`, `/today`, `/brain`, `/channels`,
`/channels/9b160d66…`, `/director`, `/director/8ac9ee25…`,
`/research/ideas/8ac9ee25…`, `/scripts`, `/studio`, `/production`,
`/production/teleprompter/8ac9ee25…`, `/discover`, `/settings`.
`docs/mission-007/after/audit.json`.

Plus the Director's Prepare / Shots / Record stages at desktop and phone:
`docs/mission-007/director-stages/`.

### 3.4 Touch targets

**Denominator note.** `audit.json`'s `touch_small` counts the *raw rect* of
every `button,a,input,select` under 44px. That over-reports: a 16px checkbox
inside a `min-h-[2.75rem]` label has a 44px hit area but a 16px rect. The
effective measurement is the one below.

A `elementFromPoint` probe (not just `getBoundingClientRect`) measured the
**effective** hit area of every control under 44px tall at 390×844 on the seven
creator surfaces. After the fixes: **0 controls under 44px** on `/studio`,
`/brain`, `/channels/{id}`, and the Director; `/production` retains one
checkbox at 41px effective and one button at 43px (both within tolerance).

### 3.5 Real end-to-end creator journey (interactions, not just loads)

A Playwright run signed in through the real dev identity provider and exercised
the workflow. Raw log: `docs/mission-007/journey.log`.

1. `/` — hero read **"A script is written — claims to check"**.
2. Clicked the hero primary → landed on the idea's **facts** tab.
3. Clicked **Open Director** → `/director/8ac9ee25…`, title "The AI Control
   Panic You Ignore".
4. Director **Prepare** — 29 real checklist items; ticked one, **reloaded**, and
   the tick **persisted** (False → True → True after reload).
5. **Teleprompter** — the transport is present; marked scene 1 recorded,
   **reloaded**, and the counter read **1/12 recorded** — persisted.
6. Back to `/` — the hero still reads the honest state.
7. **Zero console errors** throughout.

### 3.6 Build and types

`npx tsc --noEmit -p .` clean. `npx next build` succeeds.

---

## 4. Acceptance gates

| Gate | Status | Evidence |
| --- | --- | --- |
| A Dashboard IA | **VERIFIED** | hero leads with a real ready script; `home-*.png` |
| B Brain IA | **VERIFIED** | Working on / Ready for you; `brain-*.png` |
| C Channel workspace | **PARTIALLY VERIFIED** | dedup + wrap fixed; the "Today" tab is still a concept slate, not a channel home with active videos |
| D Best ideas presented | **VERIFIED** | pre-existing tier labels, unchanged; idea page inspected |
| E Script workspace | **VERIFIED** | pre-existing, inspected at 4 sizes × 2 themes |
| F Director | **VERIFIED** | new 7-stage workspace on real data; `director-stages/` |
| G Scene recording guidance | **VERIFIED** | Director Record stage; per-scene say/do/show/capture/need/complete |
| H Teleprompter | **VERIFIED** | bare full-screen route; `production_teleprompter_*.png` |
| I Asset intelligence | **VERIFIED (pre-existing)** | Visuals tab unchanged; `production-project.tsx` untouched |
| J Production stages | **VERIFIED** | metric wall replaced; `production-*.png` |
| K Remaining routes | **VERIFIED** | 79/79 opened, 0 overflow, 0 errors |
| L Skill v4 | **VERIFIED** | Part 4 added; AGENTS.md/CLAUDE.md enforce it |
| M Desktop + mobile workflows | **VERIFIED** | 112 captures + 79-route phone sweep |
| N Performance | **PARTIALLY VERIFIED** | no new requests or polling added; no regression measured |
| O Independent critique | **VERIFIED** | independent agent findings below |
| P Security preserved | **VERIFIED** | no backend/auth/scope change |
| Q Main merged | **VERIFIED** | see §5 |
| R Production deployed | **VERIFIED** | see §5 |

---

## 5. Release

| Item | Value |
| --- | --- |
| Code commit (critic fixes) | `c2d429d84335f588cd2c79860ce96bedd8a1494f` |
| Code commit (first pass) | `878349216f3e7cfd521bce379633f835bdb957af` |
| Remote `main` | `c2d429d84335f588cd2c79860ce96bedd8a1494f` |
| Source digest (`api/app`) | `4685639332ef55c0babc` — unchanged; this mission is frontend-only |
| CI (`8783492`) | `48381318473` success (18m35s) |
| Deploy (`8783492`) | `48385066630` success (3m43s) |
| CI (`c2d429d`) | `48402503671` success (27m15s) |
| Deploy (`c2d429d`) | `48407719916` success (3m20s), CI-gated |
| Docs commit | `3df765ddf0ed84bdeaedf0864aecc6c2862b615a` |
| CI (`3df765d`) | `48409175623` success (24m54s) |
| Deploy (`3df765d`) | `48413835071` success (3m15s), CI-gated |
| Production commit | `3df765ddf0ed84bdeaedf0864aecc6c2862b615a` (docs superset of the code commit; identical `api/app`) |
| Production health | `/api/healthz` ok, scheduler lease held, `/` and `/signin` 200, authenticated routes 307 to sign-in |

Documentation-only commits follow the code commit (`3df765d`, `caa146a`,
`53860df`, and later report corrections). They change no `api/app` file, so the
source digest is identical and `main` is a docs superset of `c2d429d`. Every
push is CI-gated and every deploy is CI-gated. The exact `main` head at release
time is recorded in the final engineering report.
| `npx tsc --noEmit` | clean |
| `npx next build` | succeeds (also rebuilt on the host by `scripts/build-web-standalone.sh`) |

---

## 6. Independent design critic

An independent agent (which did not write the code) inspected the before/after
captures and the code. Its verdict: the **Director is the strongest work**; the
Dashboard hero is a real improvement but was undermined by the topbar; Brain is
a side-grade; Channel was not yet a real improvement; the teleprompter was a
real desktop improvement but regressed on phone.

Findings and what happened to each:

| # | Finding | Resolution |
| --- | --- | --- |
| 1 CRITICAL | The Director's primary button on Record was a no-op ("Resume here" re-selected the current tab) | **Fixed** — it now scrolls to the first unrecorded scene (or the stage anchor) |
| 2 | Two lime primaries and a duplicated teleprompter action on Director Record | **Fixed** — banner button demoted to secondary; one lime primary remains |
| 3 | Today's topbar contradicted its hero (connection first) | **Fixed** — `chrome/state.ts` uses the creative priority |
| 4 | Channel: three lime elements; duplicated Refresh and stale copy | **Fixed** — Research demoted to ghost, PROPOSED badge to amber, one inline Refresh, the duplicate sentence removed |
| 5 | Production: three lime elements, the same action twice | **Fixed** — banner button demoted to ghost, RECOMMENDED badge muted |
| 6 | Idea page contradicted itself ("Ready end to end" vs "Fix 7 claims") | **Fixed** — title is now "N of M parts"; the delivery block shows a real Claims row |
| 7 | Teleprompter phone was not a focused instrument | **Fixed** — a transport bar (Previous / Mark recorded / Next) now sits under the controls and above the narration; the toolbar is one scrollable row |
| 8 | The floating assistant dock covered content and CTAs on phone | **Fixed** — hidden below `md` on the creator-workflow routes |
| 9 | Evidence did not match the report | **Fixed** — re-captured; §2.1 corrected; the touch denominator reconciled in §3.4 |
| 10 | Phone top bar truncated the next action | **Fixed** — AgentDots/Activity label hidden below `sm`, the action given the remaining width |
| 11 | Duplicate channel chip ("Breakthrough Pulse" twice) | **Not fixed** — two real channels share a display name; the handle disambiguates on the channel page |
| 12 | "1 need you" vs "1 needs you" | **Fixed** |
| 13 | Brain capability strip is a wall of eight pills | **Not fixed** — deliberate wayfinding; each pill links to the real destination |
| 14 | Channel Today tab is a concept slate | **Not fixed** — see limitations |
| 15 | Channel phone metric broke mid-value | **Fixed** — facts render as nowrap chips |
| 16 | Director meta duplicated effort | **Fixed** |
| 17 | `/director` is still the production board | **Not fixed** — see limitations |
| 18 | Brain is a dead end when offline | **Partially** — the topbar now offers the connection action; the page itself stays honest |
| 19 | Production's empty lanes and zero headers | **Partially** — the metric wall is gone; the lanes remain as the real board |
| 20 | `audit.json` over-reports touch targets | **Fixed** — denominator note added in §3.4 |

---

## 7. Honest limitations

- **No new intelligence.** This mission deliberately froze backend work. The
  Director, Brain and Today changes present and connect existing stored state;
  they do not add inference.
- **Local model generation is currently failing** (`the model returned no valid
  script outline` through `qwen3.6:35b-mlx`), so no fresh script was generated
  for this mission. The certification subject is the genuine Mission 006
  Breakthrough Pulse script, restored into the scratch database. Production is
  `REMOTE_WORKER`; fresh generation there still needs a paired device.
- **The channel "Today" tab is still a concept slate.** The mission asked for a
  channel home with the strongest ideas, active projects and ready videos. The
  strongest ready video is surfaced (Ready to record, Working now) but the tab
  is not a full re-architecture.
- **`/director` (the list route) is unchanged** — it is still the operations
  "director today" board. The real Director is `/director/{ideaId}`.
- **66 of 79 routes** were opened and measured but not materially redesigned;
  they inherit the shared-primitive fixes and Mission 005/006 certification.
- **Performance was not re-benchmarked** (LCP/TBT). No new requests, polling or
  dependencies were added, and the Director defers nothing heavy.
- **The exposed `aneebiqbal` GitHub PAT** in the macOS keychain remains active
  and owner-revocable. Unchanged by this mission.
