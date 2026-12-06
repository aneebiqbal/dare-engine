# Creative OS — design decision ledger and gap audit

Companion to `.claude/skills/clipdesk-ui/SKILL.md`. The skill is the visual
authority; this file records what the 3.0 rebuild actually inherited, what is
still missing, and the order the gaps will close. It is written against the
source at `main` (verified in the browser on a fresh `next dev` build, not the
stale `clipdesk-web-1` image on :3100).

## 0. Ground truth

Two generations of `web/` coexist:

- **Creator set (live):** `components/creator/*`, `components/dash/*`,
  `components/chrome/*`. Routed from `app/page.tsx`, `app/brain`, `app/ideas`,
  `app/research`, `app/discover`.
- **Legacy set (partly routed, partly dead):** `components/dashboard.tsx` and
  `dashboard-today.tsx` have no importer; `components/today.tsx` still serves
  `/today`, which `next.config.mjs` redirects to `/`.

Tokens, fonts, type roles, `.cd-status`, `.cd-index`, `.cd-mark`, motion
keyframes and the remote-brain organism are already implemented in
`app/globals.css` and match SKILL §2/§3/§5/§6. **The gap is composition and
workflow depth, not colour or type.**

## 1. Decisions held in common

| Decision | Value |
| --- | --- |
| Vibe | Editorial Graphite/Porcelain, one lime highlighter; app scale, not landing scale |
| Layout archetype | Wide primary column + narrow instrument rail; asymmetric only where there is room |
| One h1 per page, sentence case, one serif-italic or lime word | `PageHead` / `Mark` |
| Live colour | Lime means *actually running*; waiting is hollow/muted, never lime |
| Numbers | Only measured values render; an unmeasured sensor is an em dash |
| Motion | transform/opacity only; no decorative loops except the one live indicator |
| Data | Canonical projection `chrome/remote-model.ts`; no second scheduler |
| Backend | Reuse existing routes; no new dependency; `api/` untouched |

## 2. Surface audit

### P0-1 Today (`components/creator/today.tsx`) + Activity Remote (`components/chrome/*`)

Present: greeting + state sentence with facts; "Right now" live work with real
output; stored-concept recovery; hero idea with facts/evidence and real
actions; production "Up next"; attention; five-view rail (Now, Queue, Done,
Device, Mode) with a persistent transport dock, resizable rail, mobile bottom
sheet, computer cutaway driven by telemetry.

Gaps closed here:

- **Now view order.** Attention rendered before current work, so a warning was
  the first thing in the panel. Now `NowView` renders first and attention is a
  compact, expandable notice row (`AttentionCenter collapsible`). Cleared
  attention renders nothing.
- **Transport semantics.** A disabled "Play" was the primary control while
  healthy work ran. Play/Resume now renders only when nothing is generating;
  Stop stays as the individual-mission control.

Still open: the idle Today page collapses to a large empty region under
"Nothing is running"; there is no explicit "ready to use" deliverables strip
(distinct from the production board); the device cutaway's capability modules
are inferred from active capabilities rather than reported by the worker.

### P0-2 Ideas (`components/creator/ideas.tsx`)

Present: Open/Qualified/Saved/In production/Not interested filters, search,
qualified-vs-exploratory split, in-place detail, compare dialog, reject with
feedback, real actions through `idea-parts.tsx`.

Open: the refinement verbs exist on the backend (`studioApi.improveHook`,
`rewriteBeat`) but are not offered on the idea row/panel; exploratory ideas do
not explain what would qualify them beyond one sentence; no script narration
preview or scene count on the row.

### P0-3 Research (`components/creator/research-desk.tsx`)

Present: channel switch, active topics with last-researched age, three depths,
sources list (available only), runs list with pause/stop/resume and an event
timeline, live polling while a run is active.

Open — this is the largest functional gap: there is **no natural-language
research composer** (topics + depth only), no proposed-plan step, no live
progressive evidence workspace on the page (evidence lands on the idea),
and source health is binary despite the brief requiring configured / available /
exhausted / rate-limited / failed / skipped. `RunEventTimeline` exists and is
the seed for the live workspace.

### P0-4 My Brain (`components/creator/brain.tsx`)

Rebuilt on the launch page's own capability-network composition (`sections/brain.tsx`): a living `BrainCanvas variant="network"` whose energy follows the canonical execution state, eight radial hubs placed by side (left / right / top / bottom) with the selected one filled lime, and a detail panel that follows the selection with a numbered index, the step track, its real live work (`LiveOutput`, stage label, model), its recent real deliverables and one way in. A pause control holds the frame; below `md` the same eight become sequential rows so nothing depends on the stage. Every value comes from `chrome/remote-model.ts`; nothing is inferred.

Also present: one conversation with intent labels, eight contextual commands plus three questions, command confirmation for work-starting phrases, an honest offline notice, grouped memory with provenance and observed time, the real editable creative identity (`creative-identity.tsx`: approve / edit / reject through `decideCreative`), persona versions with activate, and approved/draft strategy state.

Open: assistant replies are still plain bubbles — structured response blocks (research summary, source preview, comparison, mission proposal, plan) need an assistant contract change; memory *records* are inspectable but only the creative identity is editable today.

### P0-5 Discover (`components/discover.tsx`, `video-reference.tsx`)

Present: reference cards with thumbnail, title, channel, format badge, age,
filters (text, format, angle, topic, sort), reference detail with related
references and an explicit "what this is not", IDLE/quota readout.

Open: no comparison workspace across selected references, no opportunity
generation from a selection, discovery overview metrics beyond references /
channels / searches left, and no audience-questions or coverage-gap views
(backend `discovery`, `reference-suggestions` exist).

## 3. Build order

1. Today + Activity Remote — hierarchy and transport (done), then idle-state
   composition and a real "ready to use" strip.
2. Ideas — expose hook/beat refinement, qualification path, script preview.
3. Research — composer, plan, live evidence workspace, source health.
4. My Brain — organism + capabilities, structured response blocks, memory
   editing, command palette.
5. Discover — comparison, opportunity generation, intelligence overview.
6. Shared integration, independent review passes, CI acceptance.

## 4. Review record

| Pass | Scope | Result |
| --- | --- | --- |
| Browser baseline | `/`, `/brain`, `/ideas`, `/research`, `/discover`, Activity sheet | captured at 1440×900 and 390×844, light/dark during the restyle; re-captured from a clean `next dev` for this audit |
| My Brain rebuild | `docs/ui/screenshots/brain-network/` (4 states) | 0 console errors in all four; capability network matches the launch §03 composition |
| TypeScript | `tsc --noEmit -p .` | exit 0 after the hierarchy/transport changes |

Independent specialist reviews (product, visual, interaction, motion,
a11y) run per surface after its changes land, max six screenshots each.
