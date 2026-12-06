# Round 4 — agent H contracts: design tokens, channel views, mount points, archive

Owner: H (UI/UX). Everything here is implemented on branch
`worktree-agent-a6b94ade14420f330`.

## 1. Mount-point map (for the integrator)

Every channel view lives at `/channels/{id}#<view>`. The ONLY file to edit when
wiring another workstream's component is `web/components/channel-mounts.tsx`:
import the component there and return it in place of `fallback` inside the
matching mount. Each mount already receives the props listed; the fallback is
real, working content (never a "pending" marker), so an unwired mount is still
a usable view.

| View (hash) | Mount (channel-mounts.tsx) | Expected file → export (owner) | Props passed | Fallback rendered today |
| --- | --- | --- | --- | --- |
| Creator persona (`#persona`) | `PersonaMount` | `web/components/persona/persona-panel.tsx` → `PersonaPanel` (B) | `channelId`, `onChanged` | persona editor + "What ClipDesk knows" (channel context) disclosure |
| Competitors (`#competitors`) | `CompetitorsMount` | `web/components/persona/competitors-panel.tsx` → `CompetitorsPanel` (B) | `channelId` | reference channels |
| Topic intelligence (`#topic-intel`, old `#research`) | `TopicIntelMount` | `web/components/topic-intel/topic-intel.tsx` → `TopicIntel` (C) | `channelId`, `onChanged` | research runs / investigations + daily discovery |
| Audience problems (`#audience`) | `AudienceProblemsMount` | `web/components/topic-intel/audience-problems.tsx` → `AudienceProblems` (C) | `channelId` | who the stored ideas serve (`target_audience`, `reason_to_watch`); empty state if none — never invented |
| Creative lab (`#creative-lab`) | `CreativeLabMount` | `web/components/creative-lab/creative-lab.tsx` → `CreativeLab` (D) | `channelId`, `onChanged` | "Steer the next ideas" (feedback chips → new research run) |
| Script studio (`#script`, old `#scripts`) | `ScriptStudioMount` | `web/components/script/script-workspace.tsx` → `ScriptWorkspace` (E) | `channelId`, `ideaId` (journey focus: the pick, else the idea furthest along), `onChanged` | link to the chosen idea's script + all scripts by state |
| Skills (`#skills`) | `SkillsMount` | `web/components/skills/skills-panel.tsx` → `SkillsPanel` (F) | `channelId` | the pipeline steps + link to Settings → Pipelines |
| Learning (`#learning`, old `#memory`) | `LearningMount` | `web/components/learning/learning-panel.tsx` → `LearningPanel` (F) | `channelId` | channel memory panel |
| Operations (`#operations`, old `#ops`, `#health`) | `ExecutionMount` | `web/components/execution-center.tsx` → `ExecutionCenter` (G; add a `channelId` filter prop if wanted) and `hardware-monitor.tsx` | `channelId` | channel operations (queue, providers, diagnostics) + channel health disclosure |
| Recording (`#recording`) | `RecordingMount` | `web/components/recording/recording-workspace.tsx` → `RecordingWorkspace` (I) | `channelId`, `ideaId` (journey focus) | ready-to-record queue → teleprompter |
| Editing (`#editing`) | `EditingMount` | `web/components/recording/editing-workspace.tsx` → `EditingWorkspace` (I) | `channelId`, `ideaId` | recorded / editing / review queue → production board |

Views built by H from data only (no mount): Overview, Strategy (D's
`channel-strategy-panel.tsx`, already wired), Topics, Ideas (idea artifact
cards, `idea-artifacts.tsx`), Production, Publishing, History.

If a component's real name/path differs, keep the mount name and change only
the import. A component should not render its own page title: the view intro
(`ViewIntro`) above it already says what the view is for.

The dashboard mounts E's `todays-opportunities.tsx` directly
(`dashboard-priorities.tsx` → `OpportunitiesForChannel`, with a channel
switcher); `integration-slots.tsx#TodaysOpportunitiesSlot` mounts it too when
given a `channelId`. No "Pending integration" marker remains in the app.

## 2. Navigation

`web/components/channel-views.tsx`: five journey stages, in-page, no new
sidebar items.

- Plan: Overview, Creator persona, Strategy, Skills
- Discover: Topics, Topic intelligence, Audience problems, Competitors
- Create: Ideas, Creative lab, Script studio
- Produce: Recording, Editing, Production, Publishing
- Learn: Learning, Operations, History

`VIEW_ALIAS` keeps old hashes working (`research`, `health`, `scripts`,
`context`, `memory`, `ops`, `profile`, `references`, `archive`). Other
components can switch views by setting `location.hash`.

## 3. Workspace additions (`GET /me/ui/channels/{id}/workspace`)

Additive fields (absent on an older server; the UI degrades):

```json
{
  "favorites": ["<idea uuid>"],
  "archived": {"topic_ids": ["<interest uuid>"], "runs": 1, "topics": 1},
  "journey": {
    "steps": [{"id": "topic|ideas|favorite|script|recording|footage|edit|published",
               "label": "Topic chosen", "done": true, "current": false}],
    "reached": 4, "stage": "recording", "complete": false,
    "focus": {"id": "<idea uuid>", "title": "…", "favorite": true},
    "next": {"title": "Prepare the recording", "detail": "…", "href": null, "view": "recording"}
  }
}
```

Each idea summary also carries the idea-artifact fields when the idea has them
(contract 4, read by `ui_feeds.card_copy` from `concept` or the idea row):
`premise`, `effort {level: easy|moderate|hard, why}`, `readiness
(concept_ready|script_ready)`, `exploratory`, `reason_to_watch`,
`target_audience`, `mechanism`, `viewer_payoff`, `twist`,
`original_contribution`, `required_resources[]`, `favorite`. Missing fields
stay missing (no invented sentence). Legacy `production_effort` low/medium/high
maps to easy/moderate/hard.

Journey steps are read from stored state only: topics saved → ideas exist →
a favorite pick or an approved idea → its script ready → production status
assigned/preparing/ready_to_record → recorded or a recording attached →
editing/review/ready_to_publish → published/learning.

## 4. Archive, restore, favorite, history (`api/app/ui_feeds.py`, migration 0102)

Table `ui_marks (user_id, channel_id, kind idea|run|topic, ref_id, mark
archived|favorite, prior_status, created_at)` — additive; code without it
treats every item as unmarked.

- `POST /me/ui/channels/{id}/archive` body `{kind: "idea"|"run"|"topic", ids: [uuid] (≤100), restore?: bool}`
  → `{kind, restore, done: [ids], skipped: [{id, reason}]}`.
  - idea: goes through `PATCH /ideas/{id}` logic (`status` archived ↔
    candidate), so every existing gate and audit applies; records the
    `archived` learning signal via `app.creative_memory.record_signal` when F's
    module exists (no-op before).
  - run: hidden from the workspace, dashboard "needs you" and recent lists; a
    run still queued/running/waiting is refused ("stop it first").
  - topic: paused while archived (daily discovery skips it); restore puts back
    the status it had.
  - Nothing is deleted: ideas, evidence, scripts, runs and learning stay stored.
- `POST /me/ui/channels/{id}/favorite` `{idea_id, on?: true}` → one pick per
  channel (a new pick replaces the old one); records a `liked` signal (F).
- `GET /me/ui/channels/{id}/history` → `{ideas[], runs[], topics[],
  old_failures[]}` (failures older than the 72 h the workspace shows).

All three check channel ownership (404 for anyone else) and drop the
workspace cache so the next read is fresh.

## 5. Design tokens (Editorial Graphite and Burnt Coral)

Contract: `web/app/globals.css` (`:root` light, `.dark` dark), mapped in
`web/tailwind.config.ts`. New tokens this round: `--border-strong` (3:1 UI
edges, inputs), `--accent-strong` (hover), `--focus` (focus ring),
`--elev-1/2` (resting / hovered card), `--font-display` (serif titles),
`--step-*` type scale (`display`, `h1`, `h2`, `h3`, `body`, `small`, `label`),
`--leading-*`, `--measure`; radii 4/6/8/12/16 px. Component classes: `.card`,
`.card-interactive`, `.card-selected`, `.display`, `.title-page`,
`.title-section`, `.title-card`, `.lede`, `.folio`. Primitives:
`web/components/studio-kit.tsx` (`ViewIntro`, `Disclosure`, `JourneyBar`,
`MountPoint`, `StudioEmpty`, `SelectionBar`, `SelectBox`). Live reference:
`/styleguide` (reads the variables and computes each ratio in the current
theme).

Contrast (WCAG 2.x, computed from the token values):

| Pair | Light | Dark | Needs |
| --- | --- | --- | --- |
| text / bg | 15.09 | 15.75 | 4.5 |
| text / surface-3 | 12.57 | 11.64 | 4.5 |
| muted / bg | 6.24 | 7.22 | 4.5 |
| muted / surface-3 | 5.20 | 5.34 | 4.5 |
| accent / bg | 5.40 | 7.71 | 4.5 |
| accent / surface-2 | 4.98 | 6.45 | 4.5 |
| accent / accent-soft | 5.12 | 6.68 | 4.5 |
| accent-ink / accent | 5.75 | 7.54 | 4.5 |
| needs / needs-soft | 5.43 | 6.78 | 4.5 |
| success / success-soft | 5.51 | 6.49 | 4.5 |
| danger / danger-soft | 5.30 | 5.88 | 4.5 |
| focus / surface-2 | 4.98 | 7.33 | 3 |
| border-strong / bg | 3.28 | 3.79 | 3 |
| border-strong / surface | 3.55 | 3.54 | 3 |
