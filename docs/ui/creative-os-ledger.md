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

Still open: the device cutaway's capability modules are inferred from active
capabilities rather than reported by the worker.

**Idle composition (done).** When nothing is running the page no longer leaves a
void: a two-column desk shows *Scripts you can film today* (ideas whose stored
script is ready) and *Worth a second look* (open exploratory ideas, hero
excluded), each opening the real idea. If neither exists, the server-derived next
action is shown instead. Verified at 1440×900 and 390×844 in both themes
(`docs/ui/screenshots/today-idle/`, 0 console errors).

### P0-2 Ideas (`components/creator/ideas.tsx`)

Present: Open/Qualified/Saved/In production/Not interested filters, search,
qualified-vs-exploratory split, in-place detail, compare dialog, reject with
feedback, real actions through `idea-parts.tsx`.

Open: the refinement verbs exist on the backend (`studioApi.improveHook`,
`rewriteBeat`) but are not offered on the idea row/panel; exploratory ideas do
not explain what would qualify them beyond one sentence; no script narration
preview or scene count on the row.

**Done since:** a real **narration preview** on every open idea (scene count,
estimated minutes, the script's own first spoken line, Writing/Ready/Failed) via
`scriptPreview`, and **Improve hook**, wired to `studio/improve-hook` and shown
once a script exists. Still to do: premise/originality/humour refinement needs a
beat picker over `studio.status.beats`; the row itself still carries no preview.

### P0-3 Research (`components/creator/research-desk.tsx`)

Rebuilt as a laboratory on the real routes:

- **Composer** — one natural-language sentence becomes a real channel interest
  (`POST /me/channels/{id}/interests`), then a real run
  (`POST …/research/batch`). **Bug found and fixed while testing:**
  `addInterests` answers with the channel's whole interest list, so taking
  `items[0]` researched the *first* topic instead of the new one. The composer
  now re-reads the list and matches the row by the question it wrote; verified
  in the browser (returned list of 13, first label "video editing", matched id
  correct).
- **Depth = deliverable** — Quick scan (evidence only, no ideas saved),
  Standard pass (ideas, each with a script), Deep dive (more sources/passes).
  Scope: this direction only, or every active topic. The plan line states what
  will be saved, how many configured sources will be read, and that nothing
  leaves the machine except search queries.
- **In the lab** — live runs as large panels: status, stage, elapsed, per-run
  source health (`source_plan` / `sources_skipped` / `failures`, requests and
  evidence counts), emerging ideas, and the existing SSE `RunEventTimeline`.
- **History** — every run with its honest outcome line, idea count and duration;
  select two to compare evidence and outcome; an **evidence map** draws the
  provenance from the direction to the sources it read and the ideas it wrote.
- Sources are deliberately not the hero: ten lines in the side rail, with the
  unavailable ones named and reasoned rather than counted as available.

Still open: `compare` covers recorded counters only; there is no transcript or
audience-sentiment view because none exists in the data.

### P0-4 My Brain (`components/creator/brain.tsx`)

Rebuilt on the launch page's own capability-network composition (`sections/brain.tsx`): a living `BrainCanvas variant="network"` whose energy follows the canonical execution state, eight radial hubs placed by side (left / right / top / bottom) with the selected one filled lime, and a detail panel that follows the selection with a numbered index, the step track, its real live work (`LiveOutput`, stage label, model), its recent real deliverables and one way in. A pause control holds the frame; below `md` the same eight become sequential rows so nothing depends on the stage. Every value comes from `chrome/remote-model.ts`; nothing is inferred.

Also present: one conversation with intent labels, eight contextual commands plus three questions, command confirmation for work-starting phrases, an honest offline notice, grouped memory with provenance and observed time, the real editable creative identity (`creative-identity.tsx`: approve / edit / reject through `decideCreative`), persona versions with activate, and approved/draft strategy state.

Open: assistant replies are still plain bubbles — structured response blocks (research summary, source preview, comparison, mission proposal, plan) need an assistant contract change; memory *records* are inspectable but only the creative identity is editable today.

### P0-5 Discover (`components/discover.tsx`, `video-reference.tsx`)

Rebuilt with the comparison workspace kept and extended:

- **Compare** stays at up to four references, now with **Turn this selection into
  research**: the selected titles and channels become one real topic ("what do
  they all leave unanswered") and a real standard run starts on it through the
  same `addInterests` + `research/batch` path as the Research composer.
- **Coverage gaps** — the briefs' recorded underexplored questions and audience
  problems, deduplicated across briefs and shown on the page (previously buried
  inside a collapsed panel), each labelled as public-metadata evidence.
- **Saved collections** — the channel's reference channels with kind and save
  date, and what saving does (the next run reads them as evidence).
- Real thumbnails, formats, matched terms, families and measured counts remain;
  no decorative artwork, and no commercial provider is required.

Still open: comparing beyond metadata (transcripts, sentiment) would be
fabrication — none is shown.

## 3. Build order

1. Today + Activity Remote — hierarchy and transport (done), then idle-state
   composition and a real "ready to use" strip.
2. Ideas — expose hook/beat refinement, qualification path, script preview.
3. Research — composer, plan, live evidence workspace, source health.
4. My Brain — organism + capabilities, structured response blocks, memory
   editing, command palette.
5. Discover — comparison, opportunity generation, intelligence overview.
6. Shared integration, independent review passes, CI acceptance.

## 4. Canonical development environment

One URL for review and capture: **`http://127.0.0.1:3000`** from source.

```sh
cd web && API_URL=http://127.0.0.1:8000 NEXT_PUBLIC_DEV_AUTH=1 npx next dev -p 3000
```

- The API on `:8000` is the local Compose service (`clipdesk-api-1`), healthy at `/healthz`.
- `:3100` is the **deployed container** (`clipdesk-web-1`), currently a Dec 5
  image whose copy does not exist on `main`. Do not review or certify from it;
  rebuild the image to change it.
- Never run `next build` while `next dev` is serving: they share `.next`, and the
  build leaves the dev server serving production chunks (observed: `MODULE_NOT_FOUND`
  on `/signin`). Use a separate `distDir` for verification builds, or stop dev first.
- Captures record route, theme, size, file and console errors via
  `scripts/ui_capture.py --base http://127.0.0.1:3000`.

## 6. Readiness vocabulary (single source of truth)

The server already computes a canonical `display_status`
(`api/app/dashboard.py`). `readinessOf` / `ReadinessBadge` in
`components/creator/idea-parts.tsx` derive one label from it, refined by the
stored `production_status`, and every surface uses that instead of guessing:

| State | Label |
| --- | --- |
| Idea ready to explore | accent |
| Narration ready / Needs fact check / Writing script / Script failed | done / preview / running / failed |
| Preparing package / Editing / Ready to record / Recorded / Published | accent / live / success |
| Requires your review / Changes requested | preview |

Two new `StatusKind`s (`accent`, `success`) were added to `components/ui.tsx`
with matching `.cd-status` dot colours. Today's idle desk now shows
**Narration ready to read** (scripts) and **Packages being prepared** (board
cards in a production phase), each opening its real artifact.

## 7. Review record

| Pass | Scope | Result |
| --- | --- | --- |
| Browser baseline | `/`, `/brain`, `/ideas`, `/research`, `/discover`, Activity sheet | captured at 1440×900 and 390×844, light/dark during the restyle; re-captured from a clean `next dev` for this audit |
| My Brain rebuild | `docs/ui/screenshots/brain-network/` (4 states) | 0 console errors in all four; capability network matches the launch §03 composition |
| Research lab | `docs/ui/screenshots/research-lab/` (4 states) | 0 console errors in all four; composer verified end-to-end against the live API (topic saved, run started) |
| TypeScript | `tsc --noEmit -p .` | exit 0 after the hierarchy/transport changes |

Independent specialist reviews (product, visual, interaction, motion,
a11y) run per surface after its changes land, max six screenshots each.
