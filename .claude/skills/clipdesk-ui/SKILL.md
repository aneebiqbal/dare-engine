---
name: clipdesk-ui
description: The Clipdesk visual system (porcelain + graphite + lime, Bricolage Grotesque, the motion runtime). Use whenever you build, restyle or review any Clipdesk page or component so it matches the launch page at /landing. ALWAYS load this skill first for any UI, styling, layout, component, animation or marketing-page task in this repository.
---

# Clipdesk UI system

You are building and restyling the Clipdesk web app (`web/`, Next.js App Router,
TypeScript, Tailwind) so every page shares the identity of the launch page at
`/landing` and behaves like one carefully designed creator product.

This skill is **enforceable**, not advisory. Every frontend agent must load it
before touching `web/`, follow the latest version, and may not override a rule
with a "simpler" local style. Everything you need is hard-coded below. Do not
invent colours, fonts, radii, easings or component styles. If something is not
covered here, copy the nearest pattern from the reference files and say so in
your report.

**Load path (harness-independent):** `.claude/skills/clipdesk-ui/SKILL.md`.
Repository instructions (`CLAUDE.md` and `AGENTS.md`) point every harness at
this file, so the rule survives across coding agents, not only Claude's skill
directory. If a harness cannot read `.claude/`, read the file directly from the
repository root.

**Reference implementation (read before your first change, never edit):**

- `web/app/landing/landing.css` — tokens, type, buttons, status labels, reveals
- `web/components/landing/motion.tsx` — the motion runtime (data attributes)
- `web/components/landing/primitives.tsx` — `Status`, `Kinetic`, `Arrow`, `Logo`, `SectionHead`
- `web/components/landing/brain-engine.ts`, `brain-canvas.tsx` — the Brain
- `web/components/landing/sections/hero.tsx` + `hero.css` — a complete example

## 1. The idea

Clipdesk is a creator's second brain. The interface is a calm editorial desk:
warm paper, black ink, and one highlighter. Lime means "this is live" or "do
this next". Nothing else is allowed to be loud.

The launch page is expressive. The app is the same identity turned down: same
colours, fonts, shapes and easings, smaller type, less motion, more density.

## 2. Colour (exact values)

| Name | Hex | Use |
| --- | --- | --- |
| Porcelain | `#F5F2EA` | light background |
| Paper | `#FBF9F4` | light cards and panels |
| Sand | `#EBE6DA` | light raised surface, inputs |
| Graphite | `#151515` | ink; dark background |
| Graphite 2 | `#1F1F1D` | dark cards and panels |
| Graphite 3 | `#2B2A27` | dark raised surface, inputs |
| Lime | `#D4FF45` | highlighter, primary action fill, live state |
| Coral | `#FF725E` | accent fill; errors on dark |
| Coral ink | `#C23B27` | coral as text or error on light |
| Lavender | `#B9A7FF` | second accent fill |
| Lavender ink | `#5A45C4` | lavender as text on light |
| Muted (light) | `#5C5851` | secondary text on porcelain |
| Muted (dark) | `#A9A49B` | secondary text on graphite |

Rules:

1. Porcelain and graphite cover at least 85% of any screen.
2. Lime is a fill behind graphite text, or text on graphite. **Never lime,
   coral or lavender text on porcelain, paper or sand** (fails contrast).
3. Text on lime, coral and lavender fills is always graphite `#151515`.
4. At most one lime element competes for attention per viewport: the primary
   action or the live indicator.
5. No gradients, no glows, no glass blur on panels, no drop shadows except the
   hard offset shadow in §5. Depth comes from a 1px line and a surface step.

### App tokens — replace the values in `web/app/globals.css` with these

Keep every variable name; the Tailwind config already maps them.

```css
:root {
  --bg: #f5f2ea;
  --surface: #fbf9f4;
  --surface-2: #ebe6da;
  --surface-3: #e0dacb;
  --border: #d9d4c8;
  --text: #151515;
  --muted: #5c5851;

  /* In light mode the action colour is ink; lime is the highlight behind it. */
  --accent: #151515;
  --accent-ink: #f5f2ea;
  --accent-soft: #ebe6da;
  --hi: #d4ff45;      /* highlighter fill */
  --hi-ink: #151515;  /* text on the highlighter */

  --needs: #8a5a1f;
  --needs-soft: #f1e6cc;
  --success: #2f7d46;
  --success-soft: #e1eddf;
  --danger: #c23b27;
  --danger-soft: #f6dfd9;

  --radius-sm: 6px;
  --radius: 10px;
  --radius-md: 14px;
  --radius-lg: 20px;
  --radius-sheet: 28px;

  --ease: cubic-bezier(0.16, 1, 0.3, 1);
  --shadow-float: 0 0 0 1px #151515, 6px 6px 0 0 #151515;
  --shadow-bar: 0 1px 0 rgb(21 21 21 / 0.14);
}

.dark {
  --bg: #151515;
  --surface: #1f1f1d;
  --surface-2: #2b2a27;
  --surface-3: #363531;
  --border: #3a3935;
  --text: #f5f2ea;
  --muted: #a9a49b;

  /* On graphite, lime is readable as text and as a fill. */
  --accent: #d4ff45;
  --accent-ink: #151515;
  --accent-soft: #2a3010;
  --hi: #d4ff45;
  --hi-ink: #151515;

  --needs: #e0b04a;
  --needs-soft: #2e2716;
  --success: #7fd197;
  --success-soft: #1b2a20;
  --danger: #ff725e;
  --danger-soft: #331c18;

  --shadow-float: 0 0 0 1px #f5f2ea, 6px 6px 0 0 #d4ff45;
  --shadow-bar: 0 1px 0 rgb(245 242 234 / 0.1);
}
```

Add `hi: "var(--hi)"` and `"hi-ink": "var(--hi-ink)"` to the Tailwind colours.
Both themes must work. Check every page in light and dark.

## 3. Type (exact values)

| Role | Family | Settings |
| --- | --- | --- |
| Display, page titles, card titles | Bricolage Grotesque | weight 640–700, `font-variation-settings: "wdth" 88, "opsz" 72` (titles) or `"wdth" 90, "opsz" 36` (small headings), letter-spacing −0.03em to −0.02em |
| One emphasised word in a headline | Instrument Serif Italic | weight 400, size 1.04em, letter-spacing −0.02em |
| Body, controls | Geist (already loaded) | weight 400–560 |
| Labels, metadata, code | Geist Mono | 0.72rem, uppercase, letter-spacing 0.14em |

Font files and licences are in `web/app/landing/fonts/` (SIL OFL). Load them in
`web/app/layout.tsx` exactly as `web/app/landing/layout.tsx` does
(`next/font/local`, variables `--font-bricolage` and `--font-instrument`), then
delete the duplicate loading from the landing layout.

App scale (the landing page is larger; do not copy its sizes into the app):

| Element | Size | Line height |
| --- | --- | --- |
| Page title (one per page, `h1`) | `clamp(2rem, 3.6vw, 3.25rem)` | 0.96 |
| Section title (`h2`) | `clamp(1.4rem, 2vw, 1.85rem)` | 1.02 |
| Card title (`h3`) | 1.125rem | 1.15 |
| Body | 0.9375rem | 1.55 |
| Small | 0.8125rem | 1.5 |
| Label | 0.72rem mono uppercase | 1.3 |

Rules: at most one serif-italic word per headline and never in body text.
Headlines are sentence case and end without a full stop unless they are a
sentence. Body copy stays under 70 characters per line.

## 4. Space and shape

- Spacing steps only: 4, 8, 12, 16, 24, 32, 48, 64, 96 px.
- Page gutter `clamp(1.25rem, 4vw, 3rem)`; content max width 96rem.
- Be generous: 48–64px between page sections, 24px inside cards.
- Radius: controls and chips are full pills (`999px`); inputs 10px; cards 14–20px;
  dialogs and sheets 28px.
- Lines are 1px `var(--border)`. A deliberate "editorial" rule is 1.5px `var(--text)`.
- Layouts are asymmetric where there is room: a wide column and a narrow one,
  not three identical cards. Never a grid of identical feature cards.

## 5. Components (build them exactly like this)

**Primary button** — pill, min-height 44px (56px for a page's main action),
padding 0 1.4rem, weight 560, `background: var(--hi); color: var(--hi-ink);
border: 1.5px solid var(--text)`. Hover: `box-shadow: 4px 4px 0 0 var(--text)`.
Active: `scale(0.97)`. One per view.

**Secondary button** — same shape, `background: var(--text); color: var(--bg)`.
Hover: `box-shadow: 0 0 0 4px var(--hi)`.

**Ghost button** — transparent, `border: 1.5px solid var(--text)`. Hover inverts
to the secondary style.

**Destructive** — ghost shape with `color` and `border-color: var(--danger)`.
Always confirm before the action runs.

**Input, select, textarea** — `background: var(--surface-2)`, 1px border,
radius 10px, min-height 44px. Focus: 2.5px outline in `var(--text)`, 3px offset,
plus `box-shadow: 0 0 0 5px var(--hi)`. That focus ring is used on every
focusable element in the app.

**Card / panel** — `background: var(--surface)`, 1px border, radius 14–20px, no
shadow. The one card that matters on a page may use the hard offset shadow
(`--shadow-float`) and a rotation of at most 1.5deg.

**Status label** — copy `.cd-status` from `landing.css`: mono, uppercase, pill,
1px border, a 0.42rem dot. Dot colours: live `#2F9E4F`, preview coral,
experimental lavender, planned hollow with dashed border. Use for job states:
running (lime dot, pulsing), queued (hollow), done (green), failed (coral),
paused (muted).

**Highlighter mark** — the signature. A lime block behind one word or number:
inset `12% -0.08em 4%`, radius 0.12em, rotated −1.2deg. Use it on the single
most important word of a page title or the key number on a dashboard. Once per
page.

**Section index** — mono label preceded by a lime dot with a 1.5px ink ring
(`.cd-index`). Use above section titles in place of plain eyebrows.

**Navigation** — the app sidebar keeps its structure. Active item: graphite
text, lime dot before the label, `var(--surface-2)` background, pill radius. No
coloured left rule.

**Tables** — mono uppercase column headers in muted, 1px row lines, no zebra,
row hover `var(--surface-2)`, numbers right-aligned in mono.

**Empty state** — a small original line illustration in ink (1.5px strokes, one
lime detail), one sentence, one primary button. No stock art, no emoji.

**Toast / dialog** — `var(--surface)` with `--shadow-float`, radius 20–28px.

**Icons** — 1.5–1.6px strokes, round caps and joins, `currentColor`, 16 or 20px.

**Logo** — use `Logo` from `primitives.tsx`. Never redraw it.

## 6. Motion (exact values)

Tokens:

```css
--ease-out: cubic-bezier(0.16, 1, 0.3, 1);     /* default */
--ease-in-out: cubic-bezier(0.65, 0, 0.35, 1); /* scene changes, wipes */
--ease-snap: cubic-bezier(0.2, 0.9, 0.25, 1.15); /* small pops */
--dur-1: 160ms;  /* hover, press, focus */
--dur-2: 420ms;  /* menus, tabs, small transitions */
--dur-3: 820ms;  /* reveals */
--dur-4: 1300ms; /* headline words, scene changes */
--stagger: 55ms;
```

App rules:

1. Motion must explain a state change or guide attention. Nothing decorative
   loops in the app, except one live indicator while work is actually running.
2. Animate only `transform`, `opacity` and `clip-path`.
3. Page enter: the title rises 12px and fades in over 420ms; content follows
   with a 55ms stagger, at most six items. Nothing else animates on load.
4. Lists and cards appearing from a job (ideas, scripts, references) pop in
   with `scale(0.96) → 1` and opacity over 420ms with `--ease-snap`.
5. Tabs, accordions and drawers: 420ms `--ease-out`.
6. Never block input while something animates. Never hijack scrolling.
7. `prefers-reduced-motion: reduce` → everything is instant and in its final
   state. The global rule in `globals.css` already enforces this; do not undo it.

Launch-page motion (marketing pages only) uses the runtime in `motion.tsx`.
Mount `<MotionRoot />` once per page inside a `.cd` wrapper, then use:

| Attribute | Effect |
| --- | --- |
| `data-reveal` (`fade`, `scale`, `left`, `right`) | one-shot entrance |
| `data-scene="enter"`, `"through"`, `"pin"` | scroll progress in `--p` (0..1) |
| `data-steps="n"` | also writes `data-step="0..n-1"` |
| `data-live` | CSS animations inside pause while off screen |
| `data-tone="light\|dark\|lime\|sand"` | nav recolours over the section |
| `data-magnetic` | pointer-follow nudge on a button |
| `data-cursor` | writes `--mx`, `--my` in −1..1 |

Never add `data-reveal` to elements inserted after first render. Do not add
GSAP, Framer Motion, Three.js, Lenis or any animation dependency.

**The Brain** — `<BrainCanvas variant="loop|network|finale" tone="light|dark" />`.
In the app it may appear in exactly two places: the dashboard header while
research is running (`network`, small, `tone` matching the theme) and empty
states for research. It is never a background texture.

## 7. Voice

Plain, warm, specific. "Three ideas are ready" not "Your content pipeline has
been successfully processed". Say what is true: label anything unfinished with
a status label (Preview, Experimental, Planned). Never show a number that was
not measured. Never promise views.

## 8. Accessibility and performance (hard requirements)

- Text contrast at least 4.5:1; large text and UI lines at least 3:1.
- Every control reachable and operable by keyboard; visible focus ring from §5.
- Touch targets at least 44×44px. Nothing depends on hover.
- One `h1` per page, headings in order, landmarks present, images have alt text.
- No horizontal scroll at 360px wide.
- No layout shift: set width and height on images; fonts use `display: swap`.
- No new dependencies. No image over 150 KB. Inline SVG for illustrations.

## 9. How to work — one page at a time

For each page in the order below:

1. Read the page file and the components it renders. Do not change data
   fetching, routes, API calls, props or behaviour. This is a restyle.
2. Screenshot it before, at 1440×900 and 390×844, in light and dark.
3. Apply §2–§6. Prefer changing shared components in `web/components/ui.tsx`
   once over restyling the same thing on many pages.
4. Screenshot it after, at the same four combinations. Look at the images. Fix
   clipping, overlap, low contrast, cramped spacing, anything that looks
   unintentional. Repeat until clean.
5. Run `cd web && npx tsc --noEmit -p .` and keep it clean.
6. Append one row to `docs/ui/restyle-ledger.md`: page, files changed,
   before/after screenshot paths, anything not finished. Then take the next page.

Order:

1. Foundation: tokens in `web/app/globals.css`, Tailwind `hi` colours, fonts in
   `web/app/layout.tsx`, shared components in `web/components/ui.tsx`,
   `shell.tsx`, `nav.tsx`
2. `/signin`, `/signup`, `/reset`, `/verify`
3. `/` (dashboard)
4. `/channels`, `/channels/[id]` and its tabs (overview, discover, research, ideas)
5. `/research`, `/research/ideas/[id]` (idea and Script Studio)
6. `/production` (board, plan, teleprompter)
7. `/clips`, `/clips/[id]`, `/export/[id]`
8. `/settings` and its sub-pages
9. `/admin` and its sub-pages
10. `/help`, `/privacy`, `/terms`, `/pricing`, `/styleguide`

Rules while working:

- Do not edit anything under `web/app/landing/` or `web/components/landing/`.
- Do not touch `api/`, migrations, or tests outside `web/`.
- Do not commit, push or deploy unless told to.
- If a page cannot be rendered (needs a signed-in user or a running API), say
  so in the ledger instead of marking it done from the source.
- Stop and report if a change would alter behaviour, remove a feature, or need
  a new dependency.

## 10. Done means

Every page in the list has before and after screenshots in light and dark at
both sizes, passes §8, uses only values from this file, and has a ledger row.
`/styleguide` shows every component from §5 in both themes.

## 11. Landing-to-application patterns (the 3.0 rebuild)

Patterns proven in production by the creator surfaces, extracted from the launch
source. They are additive: they do not replace §2–§6, they show how to compose
them for dense product screens.

### Composition archetypes

| Archetype | When | Recipe |
| --- | --- | --- |
| Capability network | A living system with several real functions | `BrainCanvas variant="network"` whose `energy` follows real execution state; hub buttons positioned by side (`left/right/top/bottom`) around it; a detail panel that follows the selection with a numbered index, step track and one action; below `md`, the same items become sequential rows so nothing depends on the stage |
| Research laboratory | Work that takes minutes and produces artifacts | Composer at the top (natural language → real record), depth/scope controls that name their deliverable, a live bench showing progressive evidence, then a history with outcomes and compare. Keep providers in a side rail, never the hero |
| Editorial opportunity preview | An idea should read like a potential video | Ruled facts (`FactList`), a real narration preview (scene count + first spoken line), a readiness chip, then actions. Vary composition by content, not randomly |
| Instrument rail | Always-available control | One scroll container, sticky tab bar, persistent transport dock, resizable at `lg`, bottom sheet below it. Current work first; warnings compact and expandable |

### State-driven graphics

- The organism is driven by the canonical projection (`chrome/remote-model.ts`),
  never by decoration: calm when idle, alive while work actually executes.
- `RemoteBrain` for CSS-only instrument states; `BrainCanvas` where a living
  canvas earns its cost. Pause controls let the reader hold a frame.
- Cutaways and maps render measured values only; an unmeasured sensor is an em
  dash, never a guess. An evidence map draws real provenance (topic → source,
  topic → artifact) and hides itself when there is no data.

### Readiness vocabulary (single source of truth)

Derive labels from the server's own canonical state, never re-derive per page:

```
display_status  →  READINESS        (researching, ready_to_review, needs_fact_check, …)
production_status → PRODUCTION_READINESS (preparing, editing, ready_to_record, recorded, published)
```

Require the stored artifact before claiming a label (`ready_to_review` with no
script is Exploratory; a package phase with no script is "Needs narration first").
Keep approval, fact verification, narration completeness and production
readiness distinct.

### Interaction rules learned

- Selection is capped and explicit (compare holds at most four; the bar appears
  only when something is selected).
- Generate-from-selection writes a real record and starts a real run — never a
  mock result.
- Natural-language input becomes a real stored record; note that list-returning
  endpoints answer with the whole collection, so match by content, not index.
- A page must be useful when nothing is running: surface real deliverables and
  the server-derived next action instead of whitespace.
- The first-run tour never covers the one primary action. On 2026-12-15 the
  Today tour overlay (`1 / 6`) rendered on top of the daily pick and hid its
  "Start recording" CTA; the pick is the page's whole point, so the tour must be
  dismissible *and* never modal over the primary action.
- An icon-only control carries an accessible name and a visible label wherever
  space allows. The compact editor exposed Director and Permissions as bare
  icons with no text, so the creative Director — the product's core action — was
  undiscoverable; the accessible name alone is not discovery.

### Responsive and density rules

- Wide primary column + narrow instrument rail; rails collapse to strips or
  bottom sheets, never a second scrollbar.
- Hub-and-panel compositions fall back to sequential rows below `md`.
- Density: body 0.9375rem, folio labels 0.72rem mono; one lime accent per
  viewport; tables only for genuinely tabular data, otherwise ruled ledgers.

## 12. Script delivery: one continuous writing session

A script is written by a durable `script_write` mission that makes a series of
device calls (outline → narration → treatment → production package). Only the
child device job streams text, and the child changes as the mission moves.

- `script_studio.script_parent(user, idea)` is the session key;
  `script_studio.script_job(user, idea)` returns the child that is actually
  writing, falling back to the mission only while nothing is claimed. Never
  point a live view at the mission itself: it writes nothing.
- `ScriptSession` (`web/components/script-session.tsx`) takes the surface's own
  polled status and adds only the child's live text. It accumulates sections
  across child changes, seeds from the persisted `script_progress`, and never
  clears what is already on screen when a child changes or a poll drops.
- Render the creative content — hook, scenes, spoken narration, direction,
  shots — and keep the raw reply, model, tokens and tok/s in an expandable
  diagnostics block. Raw streaming JSON is never the primary view.
- Completion belongs to the parent mission, never to one child finishing. A
  child's `done` is a stage change, not the end of the script.

### Production preview (teleprompter source)

`production_plan` is the one source for the recording plan: scene-by-scene
narration, shot list, b-roll, prep, checklist, gates and the canonical
`script_state` / `package_state`. The teleprompter and the PDF read it, so they
cannot disagree. Distinguish narration-ready, package-pending, package-complete
and ready-to-record from the server's own `script_complete`, `package_state` and
`production_status`; a page never re-derives them from a body.

---

# Part 2 — Product design intelligence (skill v2, 2026-12-09)

Part 1 is the visual system. Part 2 is the product-thinking layer that sits on
top of it. Both are mandatory for any frontend change. A page that follows the
tokens but violates the product rules below is not done.

## A. Product design intelligence

Before writing any UI, answer in this order and keep the answers on screen:

1. **Whose screen is this?** Creator or operator. Never mix the two.
2. **What is the immediate objective?** One sentence, one verb.
3. **What is the single most important action?** It gets the primary button.
4. **What can be removed?** Every field, badge, card and paragraph that does
   not serve the objective is a defect.
5. **What is the next step after this screen?** The screen must hand off.
6. **What happens if the user is interrupted?** State is persisted; a return
   resumes, never restarts.

Rules:

- **Progressive disclosure.** The creator sees the decision, not the database.
  Scores, tokens, leases, job ids and model names belong in an expandable
  diagnostics area, never in the primary flow.
- **One decision per view.** If two actions compete for primary emphasis, the
  screen is asking two questions. Split it.
- **System behaviour is understandable.** Every non-obvious state gets a short
  human sentence and a recovery action ("Waiting for your connected device —
  research resumes when it comes online"). Never a raw error, never a spinner
  with no explanation.
- **User control is preserved.** Destructive or irreversible actions confirm.
  Non-destructive actions are undoable or reversible. The user can always leave.
- **Design for interruption.** Autosave edits, persist progress, keep the
  last screen's content during refresh, and never place a modal that blocks
  recovery.

## B. Visual design excellence

- **Hierarchy first.** One `h1`, one dominant action, one highlighter accent per
  viewport. If two elements have equal weight, neither leads.
- **Type.** Use the Part 1 scale. Page title `clamp(2rem,3.6vw,3.25rem)`, section
  `clamp(1.4rem,2vw,1.85rem)`, card `1.125rem`, body `0.9375rem/1.55`, label
  `0.72rem` mono uppercase. Never shrink body text below `0.8125rem`.
- **Spacing rhythm.** Only the Part 1 steps (4/8/12/16/24/32/48/64/96). Space
  between sections 48–64px; inside cards 24px. Whitespace is a layout tool, not
  an accident.
- **Surfaces.** Background → surface → surface-2 is the only elevation order.
  Depth comes from a 1px line and a surface step. No drop shadows except
  `--shadow-float` on the single element that matters. Do not wrap every element
  in a card.
- **Colour.** Porcelain/graphite cover ≥85% of a screen. Lime is the single
  "do this next / live" signal. Coral is error. Lavender is the second accent.
  Colour always means something; decorative colour is removed.
- **Density.** Calm, editorial, dense enough to work. A creative tool is not a
  marketing page: prefer ruled ledgers and tables over grids of identical cards.
- **Icons.** One system (`@/components/icons`), 1.5–1.6px strokes, 16/20px,
  `currentColor`. Icon-only controls carry an `aria-label`.
- **Empty states.** One original ink illustration (or none), one honest sentence
  about why it is empty, one primary action. Never a generic "No data".

## C. Interaction design

- **Acknowledge immediately.** Every press gives a visible state within
  `--dur-1` (160ms). Optimistic updates only where a rollback is safe.
- **Predictable navigation.** One global sidebar; the active row is marked with
  `aria-current="page"`, graphite text, a lime dot and `surface-2`. The active
  channel is always visible and one tap away.
- **Keyboard.** Every control reachable and operable; the Part 1 focus ring is
  visible on every focusable element; focus is trapped in dialogs and restored
  on close; `Esc` closes sheets and menus.
- **Touch.** Essential mobile controls are ≥44×44 CSS px. Where a visual element
  is smaller, enlarge the invisible hit area (`min-h-[44px]`, `p-3`, or an
  absolutely-positioned inset hit area) instead of inflating the visual.
- **Forms.** Labels above fields, inline validation on blur, a single submit
  action, and a clear error with a recovery step. Never clear a half-filled form
  on navigation.
- **Loading.** Keep existing content during refresh; use skeletons only where a
  first paint would otherwise be blank; stream progressive results as they
  persist. Never show a fake progress bar.
- **Errors.** What failed, what was preserved, what to do next. Technical detail
  lives in a diagnostics disclosure.

## D. Creator-specific experience

The product is a creative director, not a dashboard. Map every surface to the
real workflow:

| Surface | The creator's question | The answer must be |
| --- | --- | --- |
| Today | What should I do now? | One dominant next action |
| Discover / Ideas | What is worth making? | The best few, with a reason |
| Studio / Script | What am I making, and how? | Concept + readable script |
| Prepare | What do I need before I record? | A checklist with owners |
| Record / Teleprompter | What do I say and do in this scene? | Dominant narration |
| Production / Edit | What is left to finish? | Real tasks and progress |
| Publish | Is it ready, and how do I ship it? | Readiness + checklist |
| Brain | What is the AI actually doing? | Real job state in plain words |

- **Idea comparison.** Show premise, viewer promise, effort, payoff and "why it
  fits this channel". Keep evaluator scores in a secondary disclosure.
- **Script reading.** Spoken narration is visually dominant; action, visual,
  evidence and editing are separate, accessible layers.
- **Recording.** A focused mode with no navigation or analytics; large readable
  narration; previous/next; mark complete; resume after refresh.
- **Assets.** Group by scene → type → readiness → source → rights → action. Never
  a fake thumbnail. Distinguish ready-to-use, attribution-required, reference
  only, creator-must-produce and rights-unknown.

## E. Engineering requirements

- **Reusable primitives first.** `web/components/ui.tsx`, `shell.tsx`,
  `chrome/*`. Do not restyle the same control on N pages; change the primitive.
- **Tokens only.** No new hex, radius, easing or font. Add a token if the system
  genuinely lacks one, and say so.
- **Semantic markup.** Landmarks, one `h1`, headings in order, labelled form
  controls, `alt` text, `aria-current`, `aria-expanded`, `aria-modal`.
- **Responsive.** No horizontal scroll at 360px. Hub-and-panel collapses to
  sequential rows below `md`. Production workspaces go full-width.
- **Performance.** Prefetch routes, dedupe requests, paginate large lists,
  defer heavy components, keep polling bounded. Animate only `transform`,
  `opacity` and `clip-path`.
- **No new dependencies** for styling, animation or icons. The motion runtime in
  Part 1 is enough.
- **Stable behaviour.** Do not change data fetching, routes or API contracts in
  a restyle. A UI pull request that changes behaviour says so explicitly.

## F. Visual certification protocol (mandatory)

A screenshot nobody inspects is not certification. For every materially changed
page:

1. Open the real running app in a browser (not a storyboard).
2. Capture **before** at 1440×900 and 390×844, light and dark.
3. Audit the before image against this skill; note concrete defects.
4. Implement.
5. Capture **after** at the same four combinations plus the relevant state
   (empty, loading, error, dialog, mobile nav).
6. **Look at the images.** Run two passes:
   - Pass 1 functional/structural: primary action obvious? navigation sensible?
     hierarchy right? responsive? nothing clipped?
   - Pass 2 craft: spacing consistent? type refined? alignment intentional?
     surfaces coherent? anything unnecessary? same product?
7. Fix and re-capture until clean.
8. Interact, don't just load: click the primary action, open the menu, navigate,
   edit, resume. Verify with the browser console that there are no errors.
9. Record a row in `docs/ui/restyle-ledger.md` with before/after paths and any
   unfinished item.
10. Never claim a page is certified from source alone, and never commit
    screenshots that expose private account data.

## G. Design anti-patterns (prohibited)

- Generic AI-SaaS dashboards: equal cards, rainbow charts, metric walls.
- Card-in-card, a border on everything, a badge on everything.
- Decorative gradients, glows, glass blur on panels, drop shadows everywhere.
- Oversized headings and giant empty hero space on a working screen.
- Technical metadata in a creator flow (scores, tokens, leases, job ids).
- Dense unstructured paragraphs where a ledger or table belongs.
- Five buttons competing for one decision; inconsistent button styles.
- Decorative animation that delays an action; fake progress.
- Placeholder controls, dead buttons, fake thumbnails, invented links.
- Nested navigation and per-page sidebars; losing the active channel.
- An empty state with no action; an error with no recovery.

## H. Skill evolution

- This skill is versioned. Current version: **5.0.0** (2026-12-10).
- Major rule changes are recorded here with the why, and never made silently by
  a runtime agent. A proposal to change a production design rule is an eval:
  state the defect, the rule, the replacement and the before/after evidence.
- v1.0.0 (2026-12-05): the visual system (Part 1) — tokens, type, components,
  motion, script delivery.
- v2.0.0 (2026-12-09): added Part 2 — product design intelligence, interaction
  and creator-experience rules, the mandatory visual certification protocol,
  the anti-pattern list and this evolution log. Triggered by Mission 005.
- v3.0.0 (2026-12-09): added Part 3 — the enforceable product-design workflow:
  product thinking, creator-specific intelligence per surface, implementation
  discipline, the mandatory review loop, the prohibited anti-pattern list and
  harness-independent discovery. Triggered by Mission 006.
- v4.0.0 (2026-12-09): added Part 4 — the mandatory pre-flight, the hard product
  rules and the evidence discipline. Triggered by Mission 007.
- Future agents modifying `web/` must load this skill first. `CLAUDE.md` and
  `AGENTS.md` at the repository root both point here; the file is tracked in git
  even though `.claude/` is ignored, so the rule travels with the checkout.

---

# Part 3 — Enforceable product-design workflow (skill v3, 2026-12-09)

Parts 1 and 2 define how Clipdesk looks. Part 3 defines how it must behave and
how every frontend agent must work. A page that follows the tokens but violates
Part 3 is not done.

## I. Product thinking (answer before writing UI)

For every screen, answer these in order. The answers decide the layout; if an
element does not serve one, remove it.

1. **What does the user want to accomplish?** One sentence, one verb.
2. **What is the next useful action?** It gets the primary button. If there is
   no next action, the screen is a dead end — add one or do not build it.
3. **What information is essential right now?** Only that is on the first
   viewport. Everything else is one disclosure away.
4. **What can stay hidden until requested?** Scores, evidence, tokens, job ids,
   raw model output, research provenance, audit fields.
5. **What should the system do automatically?** Discovery, enrichment,
   claim-checking, scheduling, recovery. Never make the creator click through a
   step the Brain can do.
6. **What happens when the user returns later?** State is persisted; the screen
   resumes at the same place with the same content, never a restart.
7. **What happens when work fails?** A human sentence, the preserved state, and
   a recovery action. Never a raw error and never a spinner with no explanation.

## J. Design craftsmanship (hard requirements)

- **Intentional typography.** One `h1`; Part 1 scale; one serif-italic word per
  headline; body ≥ `0.8125rem`; measure ≤ 70ch for reading surfaces.
- **Consistent spacing rhythm.** Only the Part 1 steps. 48–64px between sections,
  24px inside cards. No one-off `17px`/`26px` values.
- **Strong visual hierarchy.** Background → surface → surface-2 is the only
  elevation. One dominant action, one lime accent per viewport.
- **Appropriate information density.** A creative tool is dense but calm. Ruled
  ledgers and tables for tabular data; never a wall of equal cards.
- **Editorial composition.** Asymmetric where there is room (wide column + narrow
  rail). Never three identical feature cards in a row on a working screen.
- **Consistent surfaces and borders.** 1px `var(--border)`; the 1.5px ink rule
  only for deliberate editorial emphasis; `--shadow-float` on at most one
  element per viewport.
- **Purposeful contrast.** Text ≥ 4.5:1, UI lines ≥ 3:1. Colour means state:
  lime = next/live, coral = error, lavender = second accent, needs = blocked.
- **Coherent iconography.** `@/components/icons` only, 1.5–1.6px strokes, 16/20px,
  `currentColor`, `aria-label` on icon-only controls.
- **Appropriate motion.** Part 1 motion rules. Motion explains a state change or
  guides attention; nothing decorative loops in the app.
- **Refined microcopy.** Plain, warm, specific. "Three ideas are ready", not
  "Your pipeline completed successfully". Label anything unfinished (Preview,
  Experimental, Planned). Never show an unmeasured number, never promise views.
- **Responsive composition.** No horizontal scroll at 360px; hub-and-panel
  collapses to sequential rows below `md`; production workspaces full-width;
  primary action reachable at 390×844.
- **Accessible interaction.** Keyboard operable, visible focus ring, landmarks,
  one `h1`, labelled controls, `aria-current`/`aria-expanded`/`aria-modal`,
  touch targets ≥ 44×44.

## K. Creator-specific intelligence (the product is a creative director)

Map every surface to the real workflow. The creator's question is the heading;
the answer is the body; the next action is the primary button.

| Surface | The creator's question | The answer must be |
| --- | --- | --- |
| Today / `/` | What should I do right now? | One dominant next action derived from real channel + production state |
| Channel home | What is this channel and what is next? | Best opportunities, active videos, Brain activity, next action |
| Discover / Ideas | What is worth making? | The best few, with a reason, not every candidate |
| Idea detail | Why this, and why for me? | Premise, payoff, fit, effort, primary action |
| Studio / Script | What am I making and how? | Concept, readable script, scene navigation |
| Director | What is the creative plan? | Vision, preparation, shots, recording, review, edit, publish |
| Prepare | What do I need before I record? | A checklist with owners and missing assets |
| Record / Teleprompter | What do I say and do in this scene? | Dominant narration, action, visual, next scene |
| Visual assets | What do I need to show? | Scene → asset → rights → readiness → action |
| Production / Edit | What is left to finish? | Real tasks, real progress, next action |
| Publish | Is it ready and how do I ship it? | Readiness, titles, thumbnail, description, checklist |
| Brain | What is the AI actually doing? | Real job state in plain words, plus commands |
| Feedback | Did the AI learn what I meant? | Bounded adjustment, reversible, visible |

Rules:

- **Channel-centric navigation.** The active channel is always visible and one
  tap away, and its context persists across Ideas, Scripts, Studio, Production
  and Brain. Never make the creator re-filter a global page.
- **Recommendation review.** Show the best qualified idea first. Present premise,
  why it matters, why it fits, what happens, payoff, effort and the primary
  action. Evaluator dimensions and evidence live in a secondary disclosure.
- **Creative comparison.** At most four selectable candidates; compare shows
  premise, payoff, effort and differentiation, not raw scores.
- **Story development.** An accepted opportunity leads to real deeper
  investigation and a small set of qualified directions (2–3), each explaining
  what happens, why it entertains, what differs, what to record, what equipment
  and how hard. Never manufacture approval.
- **Script reading.** Spoken narration is visually dominant and separated from
  camera direction, on-screen action, required visuals, supporting facts and
  editing guidance. Scene navigation is always available.
- **Scene editing.** Small edits never regenerate the whole script. A sentence
  rewrite touches one beat and leaves every other scene and manual edit intact.
- **Preparation.** A real checklist with owners and missing assets, not generic
  tips.
- **Recording.** A focused mode: current scene, narration, camera instruction,
  required action, required visual, estimated duration, relevant assets, scene
  completion, next scene. Previous/next, mark complete, pause/resume, copy
  narration, notes, teleprompter, fullscreen, font size, scroll speed, keyboard
  controls, mirrored mode. No navigation or analytics.
- **Shot planning.** Scene → key visual, narration, shot direction, on-screen
  action, timing, required assets, transition. Distinguish illustrative
  storyboard previews from recorded footage.
- **Visual assets.** Group by scene → type → readiness → source → rights →
  action. Never a fabricated thumbnail or an invented link. Distinguish
  ready-to-use, attribution-required, reference-only, creator-must-record,
  creator-must-create, rights-unknown.
- **Editing.** Assembly order, A-roll, B-roll, cuts, graphics, captions, visual
  reveals, sound, music, pacing, transitions. A structured editing guide is
  mandatory even when no native editor integration exists.
- **Publishing.** Title and alternatives, thumbnail composition, description,
  chapters, Shorts opportunities, checklist. Publishing is always explicitly
  authorized — never automatic.
- **Creator feedback.** Feedback changes bounded preferences and the change is
  visible and reversible. A numeric change alone is not proof of better
  recommendations.
- **Continuous AI assistance.** The Brain does real scheduled work and reports it
  honestly; a temporary research instruction is distinct from a permanent
  preference.

## L. Implementation discipline

- **Reuse first.** `web/components/ui.tsx`, `shell.tsx`, `chrome/*`,
  `creator/*`. Change the primitive once; do not restyle the same control on N
  pages.
- **One design system.** Tokens only. No new hex, radius, easing, font or
  component style. Add a token only if the system genuinely lacks one, and say so.
- **Preserve server-side authorization.** Never move an ownership check into the
  browser. Tenant scope is enforced in the API (`load_for_viewer`, `_owned_idea`,
  org peers).
- **Real persisted state.** No placeholder functionality, fake progress, mock
  results or invented links. If a capability is unavailable (no device, no key),
  say so honestly and preserve the curated experience.
- **States.** Every data surface handles loading, error, empty and populated.
  Loading keeps existing content; errors have a recovery; empty states have one
  honest sentence and one action.
- **Performance.** Reuse the cache, dedupe requests, prefetch routes, paginate
  large lists, defer expensive components, bound polling. Animate only
  `transform`, `opacity`, `clip-path`.
- **Keyboard and touch.** Every control reachable and operable; essential mobile
  controls ≥ 44×44.
- **No new dependencies** for styling, animation or icons.

## M. Mandatory review loop (certification)

A screenshot nobody inspects is not certification. A page in a spreadsheet is
not a redesigned page. For every materially changed creator-facing route:

1. **Inspect the existing page** and read the code it renders.
2. **Understand the user objective** (Part 3 I).
3. **Capture baseline** at 1440×900 and 390×844, light and dark.
4. **Identify unnecessary information** and note concrete defects.
5. **Implement** the smallest change that fixes them.
6. **Open in the browser** and capture after at the same four combinations plus the
   relevant state (empty, loading, error, populated, dialog, active workflow,
   completed workflow).
7. **Inspect the images.** Two passes:
   - Pass 1 usability/function: primary action obvious, navigation sensible,
     hierarchy right, responsive, nothing clipped, interactions work.
   - Pass 2 craft: spacing consistent, type refined, alignment intentional,
     surfaces coherent, nothing unnecessary, same product.
8. **Exercise interactions**, not just load: click the primary action, open the
   menu, navigate, edit, resume. Check the console for errors.
9. **Obtain independent critique** from a second agent that did not write the
   page, and fix material findings.
10. **Capture final evidence** and record the exact coverage denominator
    (which routes, which sizes, which themes, which states). Never claim a route
    you did not open.

## N. Prohibited anti-patterns

- Generic AI-generated SaaS pages: equal cards, rainbow charts, metric walls.
- Endless grids of equally weighted cards; card-in-card; a border on everything.
- Excessive badges; technical metadata in a creator flow.
- Fake progress; unclear next actions; dead buttons; placeholder controls.
- Giant headings and giant empty hero space on a working screen.
- Excessive decorative gradients, glows, glass blur on panels.
- Inconsistent spacing; unnecessary nested navigation; losing the active channel.
- Scripts presented as giant mixed paragraphs; production instructions too vague
  to execute.
- Invented asset links, fabricated thumbnails, copyrighted media labelled free.
- Claiming a route is certified from source, a spreadsheet or HTTP 200 alone.

## O. Route ownership and evidence

Every route has one owner and one of four states, recorded separately:

- **Inventoried** — exists in `find web/app -name page.tsx`.
- **Audited** — read against this skill, defects listed.
- **Implemented** — the fix landed.
- **Certified** — opened in a browser, screenshots inspected, interactions
  exercised, console clean, at the declared sizes/themes/states.

A route is only *certified* at the denominator actually inspected. Report the
exact denominator (`N of M routes × sizes × themes × states`).

---

# Part 4 — Enforcement (skill v4, 2026-12-09)

Parts 1–3 define the system and the workflow. Part 4 makes them a gate: a
frontend change that skips the loop is not done, and a report that claims a
surface it never opened is not accepted.

## P. The mandatory pre-flight (every materially changed surface)

Do these in order. Keep the answers on screen; if an element does not serve
them, remove it.

1. **Read this skill** before touching `web/`.
2. **Open the real page** in a browser and read the code it renders. Never
   certify from source.
3. **Capture the baseline** at 1440×900 and 390×844, light and dark.
4. **Answer the product questions** (Part 3 I): the user's verb, the next
   action, what is essential now, what can be hidden, what the system should do
   automatically, what happens on return, what happens on failure.
5. **Name the defects** in the baseline image: competing primaries, a metric
   wall, technical metadata in a creator flow, duplicated lines, dead ends.
6. **Implement the smallest change** that removes them, changing the shared
   primitive once rather than restyling the same control on N pages.
7. **Capture after** at the same four combinations plus the real states
   (empty, loading, error, populated, active workflow, completed workflow).
8. **Inspect the images in two passes** — usability, then craft — and repair.
9. **Exercise the interactions**, not just the load: the primary action, the
   menu, the navigation, the edit, the resume. Check the console.
10. **Get independent critique** from an agent that did not write the page and
    resolve the material findings.
11. **Record the evidence**: before/after paths, the exact denominator, and any
    surface you could not open and why.

## Q. Hard product rules (v4)

- **One primary action per view.** If two controls compete for the lime fill,
  the screen is asking two questions. Split it.
- **No metric walls.** A row of equal numbers is an operational report, not a
  creator surface. Show the one next action and the real stage; move counts
  into a secondary disclosure.
- **Honest states only.** Never a fake progress percentage, a fabricated
  thumbnail, an invented link, or an available worker when none is paired.
  "Waiting for your computer" is a valid, useful state.
- **The next action is derived, not hardcoded.** It comes from stored channel,
  idea, script, package and production state, and it changes when that state
  changes.
- **The active channel persists.** The creator must never re-filter a global
  page to get back to their channel.
- **The Director is a workflow, not a reader.** For a video in production the
  surface answers: what is this, what do I need, what do I say and do in each
  scene, what is missing, how do I cut it, how do I ship it — each from stored
  data, each with the next action.
- **Recording is a focused instrument.** Current scene, narration, action,
  visual, completion, previous/next, mark complete, teleprompter. No navigation,
  no analytics.

## R. Evidence discipline

- A route is *certified* only when opened, inspected, interacted with and
  console-clean at the declared denominator. State the denominator exactly.
- Report inaccessible routes with the exact reason (no data, no device, no
  permission), never as passed.
- Screenshots that expose private account data are never committed.
- The orchestrator inspects the integrated experience, not disconnected
  screenshots, before release.

## S. Skill evolution

- v4.0.0 (2026-12-09): added Part 4 — the mandatory pre-flight, the hard
  product rules (one primary action, no metric walls, honest states, derived
  next action, persistent channel, the Director as a workflow, recording as an
  instrument) and the evidence discipline. Parts 1–3 unchanged. Triggered by
  Mission 007.
- v5.0.0 (2026-12-10): added Part 5 — the populated-state mandate, the
  context-aware shell contract, the canonical generation/readiness projection,
  reversible creator feedback, safe workflow recovery, script-reading and
  recording instruments, progressive disclosure, the independent-critic gate
  and the performance gate. Parts 1–4 remain in force. Triggered by Mission 008.

---

# Part 5 — Operational gates (skill v5, 2026-12-10)

Parts 1–4 define the system. Part 5 makes the product *answerable*: a surface
that only looks right on empty fixtures, hides what has and has not been
generated, cannot be recovered, or cannot be criticised is not done.

## T. Populated-state mandate (design with real content, not empties)

A page designed only against its empty state is not designed. For every
materially changed surface, inspect **all** of these states before calling it
done, using authorized isolated data:

| State | What to verify |
| --- | --- |
| Empty | One honest sentence, one action, no fake rows |
| Loading | Existing content stays; skeletons only where first paint is blank |
| Populated (few) | Hierarchy holds with 1–3 real rows |
| Populated (many) | 20+ rows: no overflow, no layout break, pagination or virtualization |
| Long text | 60+ char titles, missing fields, and nulls do not break alignment |
| Failed | What failed, what was preserved, the recovery action |
| Completed | The deliverable is distinct from the work still missing |

Never invent a row, thumbnail, count or citation to make a screenshot look
alive. Synthetic fixtures are labelled as such in the report.

## U. Context-aware shell contract

The sidebar and the right action rail are one system and must be **contextual**,
not global furniture.

### Sidebar

- The **selected channel is always visible** and one tap from every creator
  surface; switching is instant and persists across Ideas, Scripts, Studio,
  Production, Director and Brain.
- Primary navigation answers "where do I create?" in the creator's order
  (Today → Ideas → Studio → Production → Brain → Channel). Secondary and
  administrative destinations are grouped and never mixed into the creative
  flow.
- A badge is shown only when it means "this needs you now" or "work is live".
  A count that is merely available is omitted.
- Collapsed mode keeps icons plus an accessible label; mobile is a drawer with
  focus management and `Esc` to close.

### Right action rail

- The rail answers **what is happening, what can I do, and what is next** for
  *this* page. It never repeats the page's primary action and never shows a
  permanent block of irrelevant information.
- Per surface: Today → live activity + ready deliverables; Ideas → like /
  dislike / save / refine; Research → real state + retry / resume / restart;
  Scripts → readiness + revision + open Director; Director → current stage +
  next incomplete task; Brain → instructions + attention + worker state.
- Below `lg` the rail becomes a strip or bottom sheet. It never covers the
  primary action, the narration, or a dialog.
- Model, hardware and execution detail is secondary; it is not shown on every
  creator page by default.

## V. Canonical generation and readiness projection

The creator must be able to answer, without reading logs: **what exists, what
does not, and what is running.** One canonical projection drives Today, the
topbar, Channel, Brain, Scripts, Director and Production, so the surfaces can
never disagree.

### Lifecycle vocabulary (map internal state to one creator sentence)

`not started · scheduled · waiting for device · queued · researching ·
developing · generating · partly ready · ready for review · needs creator
input · needs fact check · ready to record · failed · cancelled · completed`

### Deliverable independence

For every video project, expose each deliverable **independently**:
research, idea, concept, script, director guidance, shot list, assets,
recording plan, editing guide, publishing package.

- A completed research job does **not** mean a script exists.
- A generated script does **not** mean recording is ready.
- A queued job does **not** mean the Brain is actively working.
- A complete PDF does **not** mean factual readiness.

Every label is derived from the stored artifact; never re-derived from a body
or a filename. Require the artifact before claiming the label.

## W. Reversible creator feedback

Feedback is a first-class, inspectable, **reversible** signal.

- **Like** = a positive evaluation. **Dislike** = a negative evaluation.
  **Unlike / remove dislike** reverse the exact learning contribution of the
  previous reaction, not just its visual state.
- **Save** is a bookmark, **not** approval. Approval (accepting an opportunity,
  approving a concept or script) stays an explicit, separate action.
- Reactions persist across refresh and are scoped to the channel and creator.
- The preference effect is bounded and visible; the creator can inspect and
  reset it. Never let one rejected idea permanently bury a subject.
- Every reaction has an accessible name, a visible selected state, immediate
  acknowledgment, and a safe optimistic update with rollback on failure.

## X. Safe workflow recovery

Every failed or interrupted workflow has a real, explained action.

| Action | Meaning | Consequence to show |
| --- | --- | --- |
| Retry | Re-run the failed stage with existing inputs | Previous partial work is kept |
| Resume | Continue from the last checkpoint | No duplicate job |
| Restart | New run from the same objective and instructions | Prior versions are preserved |
| Regenerate | New version of one deliverable | Manual edits are preserved |
| Cancel | Stop at the next safe checkpoint | Saved work stays saved |
| Archive | Hide without deleting | Valued history is kept |

- Never create a duplicate job silently. Use idempotency where a double click is
  possible.
- Destructive or expensive actions confirm, and the confirmation names what is
  preserved.
- If no worker is paired, say so and queue or explain — never report a restart
  as successful when it did not run.

## Y. Script reading and recording instruments

- **Script reader.** Spoken narration is visually dominant and separated from
  camera direction, on-screen action, required visuals, evidence and editing
  guidance. Comfortable measure (≤70ch), clear scene headings, scene navigation,
  a focused reading mode, and a readiness panel that names actionable issues in
  plain language (never a validation identifier).
- **Scene editor.** A small edit touches one beat and preserves every other
  scene and every manual edit; version history and undo are available.
- **Teleprompter / recording.** A focused instrument with no app chrome: large
  readable narration, previous/next scene, play/pause, font size, scroll speed,
  mirror where available, mark recorded, resume, and a control bar that never
  covers the narration. Essential controls stay reachable at 390×844 and by
  keyboard. Scene completion persists across refresh.

## Z. Progressive disclosure and performance gates

- **Progressive disclosure.** The creator sees the decision, not the database.
  Scores, tokens, leases, job ids, model names, raw output and provenance live in
  an expandable diagnostics area, never in the primary flow.
- **Performance is a gate.** Measure before and after: initial load, cached
  navigation, channel switch, research/script/director/teleprompter open, asset
  load, duplicate requests, rendering, LCP and responsiveness. Keep polling
  bounded, dedupe requests, prefetch routes, defer heavy content, and never
  replace a usable page with a spinner. A visual change that measurably slows
  the app is not accepted without a justified tradeoff.
- **Accessibility is a gate.** Contrast ≥ 4.5:1 (3:1 for UI lines), one `h1`,
  landmarks, labelled controls, keyboard operation, visible focus, focus trapped
  in dialogs and restored on close, `prefers-reduced-motion`, essential touch
  targets ≥ 44×44, no horizontal scroll at 360px, and no hover-only actions.

## AA. Independent criticism and evidence

- No implementation agent certifies its own surface. A second agent that did
  not write the page inspects the real screenshots and interactions, scores it
  against the 100-point rubric (Part 2 §F and Part 5), and its material findings
  are fixed and re-captured.
- A route is *certified* only at the denominator actually inspected. Report the
  exact denominator and every route that could not be opened, with the reason.
- The skill is versioned; major rule changes record the defect, the rule, the
  replacement and the before/after evidence. Current version: **6.0.0**.

---

# Part 6 — Design DNA (skill v6, 2026-12-10)

Parts 1–5 define the system and its gates. Part 6 names the *canonical visual
language* extracted from the launch page, so an app screen and a marketing
screen are recognisably the same product. It is a translation table, not a
second palette.

## AB. The launch page is the north star

Read `web/app/landing/landing.css`, `web/components/landing/primitives.tsx`,
`sections/hero.css`, `sections/brain.css` and `brain-engine.ts` before the first
app change. The strongest characteristics, in order:

1. **A calm editorial desk.** Warm porcelain paper, graphite ink, one
   highlighter. Nothing competes with the work.
2. **One highlighter.** Lime marks the single live thing or the next action.
3. **Bricolage Grotesque display type**, tight leading (0.88–1.02), negative
   tracking, `wdth` 88–90. Headlines are sentence case, no full stop.
4. **Instrument Serif italic** as the human voice inside a headline — one word.
5. **Editorial rules, not boxes.** 1px hairlines and one 1.5px ink rule; a hard
   offset shadow (`--shadow-float`) on at most one element; depth from a surface
   step, never a soft shadow or a gradient.
6. **A 12-column asymmetric grid** with a wide column and a narrow one. Never
   three identical cards.
7. **The lime-dot index** (`cd-index`) and the **highlighter mark** (`cd-mark`)
   as recurring brand gestures.
8. **Kinetic type and staged reveals** on the marketing page; the app turns the
   same gestures down (Part 1 §6).
9. **The Brain as a living network** — a canvas of fragments that converge,
   with capability hubs around it. The app uses the same organism, calmly.

## AC. Functional translation (marketing → product)

The app is the launch identity at working density. Translate, do not copy:

| Launch gesture | App translation |
| --- | --- |
| 9rem hero headline | `clamp(2rem,3.6vw,3.25rem)` page title, one per page |
| Full-viewport hero stage | A compact Brain presence inside the first viewport |
| 13vw section rhythm | 48–64px between sections, 24px inside cards |
| Kinetic word entrance | One 420ms title rise; no per-word masks in the app |
| Hub-and-panel scene | A wide work column + a narrow contextual inspector |
| Marketing CTA row | One primary action; the rest are ghost/secondary |
| `data-tone` scenes | Light/dark theme only; no decorative colour scenes |

## AD. Surface hierarchy (elevation order)

`--bg` → `--surface` → `--surface-2` → `--surface-3`, separated by 1px
`--border`. Ink rule 1.5px `--text` for deliberate editorial emphasis.
`--shadow-float` on at most one element per viewport. No ambient shadows, no
gradients, no glass blur on panels. A card is a sheet, not a raised box.

---

# Part 7 — Spatial intelligence (skill v6)

The defect this part exists to remove: **a narrow content island floating in a
wide shell**. A page must use the workspace it is given. Fix the shared layout
system, not individual margins.

## AE. Layout modes (one shared primitive)

Every authenticated page declares one mode. The shell and the page container
read it; there is no per-page width hack.

| Mode | Use | Composition |
| --- | --- | ---|
| `dashboard` | Today, Brain, Director home | Full-width adaptive grid: wide primary + narrow instrument; sections reflow 12→6→1 |
| `workspace` | Ideas, Research, Studio, Library | Wide list/detail; a narrow inspector only when a selection exists |
| `reading` | Script reader, research reading | Controlled measure (≤70ch) centred inside a deliberately composed workspace; scene nav as a rail |
| `production` | Production, Director workspace, recording | Full-bleed operational surface; lane/board uses the whole width |
| `operational` | Settings, admin, analytics, tables | Efficient density; tables and ledgers span the width |
| `focus` | Teleprompter, recording | No app chrome; narration dominant; controls in a non-overlaying bar |

Rules:

- **No narrow fixed-width wrapper when the workspace is wider.** A page's
  content column is `min(available, mode-max)`; it never caps at ~600px on a
  1440px screen unless the mode is `reading`.
- **Asymmetric columns, not equal cards.** Wide + narrow (3fr/2fr, 2fr/1fr).
- **Gutters** `clamp(1.25rem,4vw,3rem)`; the shell reserves the rail only when
  the rail is open.
- **Collapse redistributes.** Collapsing the sidebar or the inspector must give
  the width back to the content, not leave a gap.

## AF. Shared layout primitives

Build once, in `web/components/layout/`:

- `Page` — gutter + mode max-width + vertical rhythm.
- `Columns` — `ratio` (e.g. `3/2`), stacks below `lg`.
- `Rail` — the narrow instrument column.
- `Section` — index label + title + aside, with the editorial rule.
- `Canvas` — a full-bleed operational surface.

Pages compose these; they do not invent `max-w-[600px]`.

## AG. Responsive contract

Check every page at 1920×1080, 1440×900, 1280×800, 1024×768, 768×1024 and
390×844. Below 768px: one column, `min-h-[100dvh]`, no horizontal scroll, the
primary action reachable. Both sidebars collapse; the inspector becomes a
bottom sheet or a slim action menu and never covers the primary action or the
narration.

---

# Part 8 — Hierarchy, interaction, motion and the review gate (skill v6)

## AH. Visual hierarchy (every page)

In order, and nothing else on the first viewport:

1. **Page title** — one `h1`, Part 1 scale, sentence case.
2. **Supporting description** — one line, ≤70ch, muted.
3. **Primary action** — one, lime fill.
4. **Current work** — the thing in progress, with its real stage.
5. **Relevant information** — only what serves the objective.
6. **Secondary information** — one disclosure away.
7. **Technical detail** — diagnostics only.

Prohibited: landing-scale headings on a working screen; tiny tracked uppercase
for ordinary content; more than one lime element competing; a metric wall.

## AI. Interaction intelligence

- One obvious primary action; the rest are secondary/ghost.
- Real workflow state, never a placeholder; loading keeps content.
- Immediate feedback (`--dur-1`); optimistic only where rollback is safe.
- Reversible where possible; destructive confirms and names what is preserved.
- Context persists (channel, selection, scroll, inspector preference).
- Keyboard operable, visible focus, `Esc` closes sheets/dialogs, focus restored.
- Touch targets ≥44×44; nothing depends on hover.

## AJ. Motion intelligence

Motion communicates, never decorates. Allowed: AI activity, task progression,
state transitions, completion, new information, selection, context change,
navigation, creative process.

- Animate only `transform`, `opacity`, `clip-path`.
- Default `cubic-bezier(0.16,1,0.3,1)`; `--dur-1` feedback, `--dur-2`
  transitions, `--dur-3` reveals.
- Nothing loops in the app except one live indicator while work truly runs and
  the signature Brain while it truly executes.
- `prefers-reduced-motion: reduce` → static final state.
- Pause expensive animation off-screen; never animate to fake work.

## AK. Signature Brain visualization

One canonical component (`web/components/brain/orb.tsx`), reused on the
Dashboard, Brain and admin overview. It consumes the canonical execution
projection (`chrome/remote-model.ts`) — never a capability list.

Required states, each visually distinct and honest: idle, researching,
developing, writing, verifying, preparing, learning, waiting, failed,
completed. No overlapping labels, no clipped text, no arbitrary node
positions, no decorative canvas. A compact variant for the dashboard and a
detailed variant for Brain. A static, accessible alternative for reduced
motion. No animation when no job is running.

## AL. Creator-specific design (per surface)

| Surface | Mode | First viewport must show |
| --- | --- | --- |
| Today | dashboard | Greeting, one next move, Brain presence, best ideas |
| Brain | dashboard | Working now, ready for you, needs attention, learning |
| Channel home | dashboard | Identity (secondary), best ideas, next action |
| Ideas | workspace | Strongest recommendation prominent, tiers, feedback |
| Research | workspace | Objective, real stage, partial findings, controls |
| Studio | workspace | Strongest concepts, comparison, approval |
| Scripts | workspace | Readiness states, compact library, actions |
| Script reader | reading | Dominant narration, separated direction, scene nav |
| Director | production | Project state, stage, next incomplete task |
| Recording | focus | Scene, narration, action, progress, transport |
| Production | production | Active projects, stage, next action, missing needs |
| Assets / Shorts | operational | Scene-linked readiness, real render state |
| Settings / admin | operational | Dense tables and ledgers, contextual help |

## AM. Mandatory visual review (screenshot-first)

For every materially changed surface:

1. Open the real page with **realistic populated data** (Part 5 T).
2. Capture **before** at 1440×900 and 390×844, light and dark.
3. **Inspect the image** and name concrete defects.
4. Implement the smallest change.
5. Capture **after** at the same combinations plus the real states.
6. **Inspect again** (usability pass, then craft pass) and repair.
7. Exercise the interactions; console clean.
8. Obtain **independent criticism** from an agent that did not write it; fix
   the material findings and re-capture.
9. Record before/after evidence and the exact denominator.

A route is not certified from source, a spreadsheet or an HTTP status. A page
with broken layout, overlapping labels, dead actions or misleading states fails
regardless of any score.

# Part 9 — Professional editor principles (skill v7, 2026-12-13)

The editor (`/studio/[ideaId]` edit mode) is a `production` surface. It obeys
Parts 1–8 and adds these rules.

## AO. Workspace composition

- The video canvas owns most of the workspace. A toolbar, an inspector and a
  timeline frame it; they never become the subject.
- One row of dense tools, one contextual inspector, one full-width timeline.
  No card-in-card, no status walls, no page-scale headings inside the editor.
- Panels collapse and give their width back to the canvas. Below `lg` the
  inspector becomes a drawer or a bottom sheet and never covers the transport.
- Everything on screen is either the current cut, the next action or its
  control. Metadata and job state live one disclosure away.

## AP. Preview is the product

- Real media only. Never a poster frame, a static image or a canvas mock in
  place of playback.
- Paused, scrubbing and playing must show the same composed frame for the same
  media time. Camera zoom, crop, padding, corners, background, captions and
  cursor are evaluated at the playhead, not baked into the source.
- A preview/export compare is a first-class control, not a screenshot. Both
  sides read the same clock.
- If a capability has no data, say so in the surface ("no cursor telemetry
  recorded"). Do not synthesise clicks, thumbnails or waveforms to fill space.

## AQ. Editing model

- One canonical plan is the source of truth. The timeline, inspector and
  Director all read and write that plan; there is no second frontend state
  machine.
- Every change is a validated transaction: preview immediately, persist on
  release, roll back on rejection, and keep a version so undo restores it.
- Stale revisions are refused with a plain sentence, never silently overwritten.
- Dragging a trim or focus point updates the preview live and commits once on
  release. A drag never fires a request per frame.
- Beginner and advanced modes change disclosure only; both edit the same plan
  and switching loses nothing.

## AR. Motion and feedback in the editor

- The playhead is GPU-only (`translate3d`); it never re-renders the tree per
  frame. Time text updates at most ~10 Hz.
- Transport controls are ≥44px, keyboard operable (`space`, arrows, home/end),
  and reachable at 390×844.
- Zoom-region and clip selection is visible in the canvas, the timeline and
  the inspector simultaneously.
- Honest states: loading keeps content; errors name the reason and preserve the
  last good plan; empty has one sentence and one action.

## AS. Evidence

- Certify the editor at 1920×1080, 1440×900, 1280×800, 1024×768 and
  390×844, light and dark, with a populated plan (real clips, real regions).
- Required states: imported recording, playing, selected clip, selected zoom,
  styling inspector, audio, Director proposal, export ready, permission denied,
  empty project. An unpopulated empty shell is not certification.
- Report the exact denominator and the states you could not open and why.

# Part 10 — Professional creative-tool design (skill v8, 2026-12-14)

A recording/editing surface is not a dashboard. It is an instrument. The rules
below apply whenever the task is an editor, timeline, canvas or inspector.

## AT. Focus mode owns the viewport

- Entering the editor collapses global navigation and secondary rails. One
  compact toolbar remains; the creator can always return without losing edits.
- Never render a marketing header, step card or metric row above the canvas.
- The canvas, timeline and inspector are the page. Everything else is a
  disclosure.

## AU. Workspace anatomy

- Compact top toolbar: back, title, saved state, undo/redo, import, export.
- Left tool strip: Select, Style, Audio, Director, Permissions (44px targets).
- Central canvas dominant; transport directly beneath it.
- Right contextual inspector, resizable and collapsible, contextual to the
  current selection (clip, zoom, cursor, audio, style, none).
- Persistent bottom timeline, resizable, never below the fold at 1440×900:
  ruler, playhead, video track with real thumbnails, zoom/camera track,
  captions, audio. Fit-project is one click.
- Cinema/focus playback hides panels on demand and restores them losslessly.

## AV. Media truth

- Real media only: real frames, real durations, real waveforms. No fabricated
  thumbnails, decorative waveforms, placeholder progress or invented links.
- A black first frame stays black and is labelled as the actual opening; a
  poster may supplement it but never replace the source.
- Loading, unavailable and failed states are each visually distinct and honest.
- Camera regions, cursor data and webcam sources come from persisted contracts;
  when evidence does not exist the surface says so instead of inventing it.

## AW. Density and feedback

- Editor density is high but calm: 32–40px lanes, mono time readouts, 1px lines,
  one accent per viewport.
- Every control has a visible selected state; the same selection is reflected in
  canvas, timeline and inspector simultaneously.
- Drag interactions update the preview live and persist once on release; a drag
  never fires a request per frame.
- Keyboard: space play/pause, arrows seek (shift = 5s), Home/End, S split,
  Cmd/Ctrl+Z undo, Cmd/Ctrl+Shift+Z redo, F fit timeline. Focused controls own
  their keys; the global handler must not double-handle.

## AX. Preview/export fidelity

- One authoritative camera model drives preview and export. Do not expose an
  easing, focus or crop the exporter cannot reproduce.
- Compare preview and export frames at matching media times, with stated
  tolerances, and disclose residuals. A compare slider is a control, not proof.
- Report the measurement denominator (times, easings, foci, aspects, speeds).

## AY. Evidence

- Capture light and dark at 1920×1080, 1440×900, 1280×800, 1024×768 and a phone
  width; inspect every image. Unopened files are not certification.
- Use original footage for certification; third-party watermarks are not
  redistribution rights.

## AN. Skill evolution

- v6.0.0 (2026-12-10): added Part 6 (Design DNA extracted from the launch
  page), Part 7 (spatial intelligence: layout modes, adaptive widths, shared
  primitives, the responsive contract), Part 8 (visual hierarchy, interaction
  and motion intelligence, the signature Brain visualization, creator-specific
  modes, the screenshot-first review gate). Parts 1–5 remain in force. Triggered
  by Mission 009.
- v7.0.0 (2026-12-13): added Part 9 — professional editor principles
  (workspace composition, preview is the product, one canonical editing model,
  editor motion/feedback, editor evidence denominator). Parts 1–8 remain in
  force. Triggered by Mission 018.3.
- v8.0.0 (2026-12-14): added Part 10 — professional creative-tool design
  (focus mode, workspace anatomy, media truth, density/feedback, preview/export
  fidelity, creative evidence). Parts 1–9 remain in force. Triggered by
  Mission 018.5.
- v9.0.0 (2026-12-14): added Part 11 — the native desktop surface (window
  composition, the compact recording transport, permission states, first run,
  media import, render/export progress, recovery). Parts 1–10 remain in force.
  Triggered by Mission 019.
- v10.0.0 (2026-12-14): added Part 12 — creative treatment intelligence (a
  treatment is a persisted decision, camera styles are real configurations,
  graphics are placed on real evidence, previews are real renders, one
  reversible transaction). Parts 1–11 remain in force. Triggered by Mission 020.
- v11.0.0 (2026-12-17): added Part 13 — Discover and the creative feed (one
  lead then a calm list, a large real preview or an honestly labelled treatment,
  earned readiness, the wide preview dialog, the evidence denominator) and
  Part 10 (Desktop startup). Parts 1–12 remain in force. Triggered by
  Mission 029.
- Current version: **11.0.0**.

---

# Part 11 — The native desktop surface (skill v9, 2026-12-14)

Parts 1–10 govern the web app. The Tauri desktop app embeds that same app, so
every token, type role, radius, easing and component rule above still applies.
Part 11 adds the rules that are specific to the native window. A desktop change
that follows the tokens but violates Part 11 is not done.

## AO. One product, one window

- The desktop window opens the **desktop home**, not a dashboard. The primary
  workflow is Record → Import → Create → Continue. Research, channels and
  persona stay one tap away in the same sidebar; they are never the first thing
  a returning creator sees.
- The native shell owns what a browser cannot do: starting the local engine and
  recording. Everything else is the same web app, the same API and the same
  database. Never fork a second editing model or a second navigation.
- The local engine starts **on launch**, behind a local starting page, and the
  window navigates to the app when it is actually serving. A window that opens
  on a connection error is a defect.

## AP. The recording transport

- One compact card, one primary action per state: **Start recording** when idle,
  **Stop** while recording. Pause, resume, mark and cancel are secondary.
- Every value is real: the source list comes from the capture helper, the
  permission state comes from macOS, the timer and marks come from the live
  session. A browser shows an honest "available in the desktop app" state rather
  than a disabled fake.
- Device selection uses the **capture tool's own device indices**. Do not pass a
  window/server display id to a capture tool that numbers its devices
  differently; enumerate the tool's devices and let the creator pick from those.
- Transport: countdown, start, pause, resume, stop, cancel, **mark moment** and
  **mark focus**. Marks are a sidecar next to the recording so they survive a
  restart. Pause stops the capture process, so the paused interval is genuinely
  not recorded.
- Keyboard shortcuts are shown on the control (`R` start, `Space` pause,
  `M` moment, `F` focus, `S` stop) and never fire while the creator is typing.
- A capability the helper cannot provide (window-specific capture, system audio
  on `avfoundation`) is labelled unsupported, not offered as a dead control.

## AQ. Permissions

- Show the **real** state of Screen Recording, Accessibility, microphone and
  camera. Never guess, never claim a permission the process does not have.
- Explain what each permission is for and what works without it. Editing an
  imported video needs no Screen Recording; say so.
- Requesting a permission opens the system prompt; the owner still confirms.
  Provide a retry. Never bypass macOS security, and never move an ownership or
  permission check into the browser.

## AR. First run

- One dialog, never a blocking wizard: what Clipdesk does, where recordings
  live, the real permission state, and four actions — Record my screen, Make a
  creative video, Import an existing video, Connect my channel.
- Dismissal persists locally. The creator can always leave and come back.
- No account setup is required for local recording and editing when the
  architecture already supports a local user.

## AS. Media truth, import and recovery

- A recording is stored locally in the app container and imported by the
  creator's own user scope. It is never uploaded silently.
- Show real imported recordings from the server's own list. An empty state is
  one honest sentence and one action, never fabricated rows.
- Import and render progress are the real job state. A failed import says what
  failed, what was preserved and how to retry.
- A leftover engine process from a previous launch is adopted or cleaned up, not
  allowed to break the next launch.

## AT. Desktop evidence discipline

- The native window cannot always be screenshotted (macOS TCC). When it cannot,
  say so and capture the exact URL the window loads; label any design harness
  clearly, and never claim a native screenshot you did not take.
- A hydration notice caused by an injected bridge is a harness artifact, not an
  app defect — record it as such rather than hiding it.
- Certify the real stack (bundled runtimes, real database encoding, real
  permissions) rather than a repository checkout. A `SQL_ASCII` local database
  returns text as bytes and breaks every string comparison; pin UTF8.

## AU. Motion graphics overlays

- An overlay is a real plan object with a timeline window and a normalised
  position on the exported canvas; it is never a decorative mock. The preview
  and the export read the same geometry, so scrubbing matches the render.
- Text is rendered by the same engine as captions (libass), so Latin and Urdu
  shape identically; rectangles use `drawbox`. The preview uses the same anchors
  and animation timing as the export.
- A graphic that cannot be rendered (a missing filter, a bad colour) is reported
  in the draft metadata and never silently dropped. A timer or counter shows a
  real changing value, not a static label.

## AV. Packaged media truth

- The packaged runtime must ship an FFmpeg that can render text. Homebrew's
  default ffmpeg (9.x) omits libass/freetype, so captions and graphics would
  silently fail in the shipped app while working in the repo. The build pins a
  minimal source-built FFmpeg and the preflight fails if `drawtext`,
  `subtitles` or `ass` is missing.
- A GUI-launched app has a minimal `PATH`; the shell puts the bundled tool
  directory on `PATH` for every child, and the API resolves `CLIPDESK_FFMPEG` /
  `CLIPDESK_FFPROBE`. Never assume a host ffmpeg is installed.

---

# Part 12 — Creative treatment intelligence (skill v10, 2026-12-14)

Parts 1–11 govern the interface. Part 12 governs the creative-intelligence layer
that decides how a video looks and behaves. A treatment that only sounds
intelligent — a label, a chat reply, a swatch — is not done.

## AW. A treatment is a persisted decision, not a suggestion

- A treatment is stored on the canonical plan (`drafts.plan.treatment`) and
  versioned with it, so undo/redo, reload and export all agree. Never keep it in
  component state or a chat transcript.
- A format resolves to **concrete validated settings**: canvas style, camera
  behaviour, graphics policy, caption mode and ending. A format that only
  changes a label is a defect.
- A creator may override the style, the camera style/settings and the graphics
  policy. The override is validated and stored; it is never silently dropped.

## AX. Camera styles are real configurations

- Subtle, natural, dynamic, presentation and manual are different validated
  `camera` settings (level, transition, easing, merge gap, lead-in, hold), not
  cosmetic names. Verify the rendered difference, not just the label.
- Manual means no automatic decisions: the creator's regions are kept.

## AY. Graphics are placed on real evidence

- A title or end card uses the idea's own title; no title means no invented
  words. A highlight is placed where real cursor telemetry clusters; no
  telemetry means no highlight. A timer or counter shows a real changing value.
- Selection follows the content: a comparison gets before/after labels, a
  challenge gets a timer, a tutorial gets a callout. Never add an overlay because
  one is available.

## AZ. Previews are real renders

- A treatment preview is a real short render of the project's own recording
  through the treatment's style, graphics and caption — never a colour swatch or
  a generic thumbnail. If the project has no recording, say so.
- Every supported effect renders in both the preview and the export. A control
  that works only in the development preview is a defect.

## BA. One reversible transaction, reviewed before it applies

- Applying a treatment is one validated transaction (`set_treatment`, style,
  camera, graphics, caption mode) with ownership and revision checks identical to
  any other edit. The creator sees the exact changes and approves them; nothing
  is applied silently and manual work is never overwritten without an undo path.
- A request that needs evidence the recording does not have (a zoom with no
  cursor telemetry, a caption mode with no transcript) is reported as needing
  review with a plain reason, never as a fake edit.

## BB. Caption treatment is real

- Caption mode (`sentence`, `word`, `none`) and the font scale are plan values
  the renderer honours; `none` really omits the caption pass. Word-level timing
  needs word timestamps — without them the render falls back to sentence lines
  and says so, rather than inventing timing.



# Part 10 — Desktop startup (skill v8, 2026-12-17)

These rules govern the native Tauri application's launch and the bundled
starting page (`desktop/dist/starting.html` + `starting.js`). They are
release gates. A build that violates them is not done, even if it compiles and
the web app renders in a browser.

## BC. The starting page reports measured reality

- The three stages are exactly `Preparing local workspace`, `Connecting to
  database`, `Starting application`. Each shows its real state (pending, active,
  done, failed) and its measured duration, read from the Rust `startup_status`
  command. Never a static spinner, never a progress bar that moves without a
  real event, never "Starting…" with no stage.
- While starting, the page polls the real state. When the engine reports ready
  it opens the app; when another live instance owns the engine it says so and
  opens that instance.
- On failure the page names the failing service, shows the real error and log
  tail, and offers working **Retry**, **Restart local engine**, **View
  diagnostics** and **Copy error report** controls. It never navigates to a URL
  that is not serving.
- If the Rust side stops answering, the page says so plainly instead of spinning
  forever.

## BD. Optional AI is optional

- Ollama, a large language model, the research worker and the network must never
  be on the critical path to a usable window. PostgreSQL, the API and the web
  server are essential and start first; the worker and the model probe start
  afterwards.
- When the local model is offline, the app still browses, records, imports,
  edits and exports, and the UI says the model is offline rather than blocking or
  pretending.

## BE. Certification is the owner's installation

- Isolated success does not certify the product. A private `HOME`, a development
  checkout or a clean port block is not the owner's machine.
- Startup is certified by launching `/Applications/Clipdesk.app` against
  `~/Library/Application Support/com.clipdesk.missions` with the owner's real
  database, ports, Docker and Ollama present, across cold, warm and
  unexpectedly terminated launches, with and without Ollama, and with occupied
  ports. Record the measured times and the real logs.
- Recovery is surgical: only processes proven to be this app's own orphans are
  reaped, and the owner's database, channels, ideas, recordings and exports are
  never deleted.

---

# Part 13 — Discover and the creative feed (skill v11, 2026-12-17)

Discover is the creator's daily editorial page, not a card grid. The owner's
feedback on the previous build: text-heavy cards, a narrow preview dialog,
repeated metadata and a wall of mono labels. The rules below are the replacement.

## BA. One lead, then a calm list

- The best idea gets one large feature: a dominant 16:9 visual area beside the
  premise, the effort and one primary action. The remaining ideas are a ruled
  list of compact rows, not a grid of equal cards.
- Metadata appears once per idea, in readable type. Never a two-column
  `You show / Effort / Camera / Prep` label grid, and never the same line
  repeated in the card and the dialog.
- No mono uppercase label stack. A single quiet line carries lane, freshness and
  source count.

## BB. A preview is real or it is labelled

- A preview is an approved, certified demonstration (`workshop_versions`.
  `approved`), shown large. Never a fabricated thumbnail, a generic stand-in or
  an invented frame.
- When no demonstration is approved, the visual area is an honest illustrated
  treatment that says "Demonstration not prepared yet" and offers to prepare it.
  It must never look like a finished video.
- The preview dialog is wide (`max-w-3xl`) with a large 16:9 area; it repeats
  nothing the page already showed.

## BC. Readiness is earned

- An idea is "Ready" only when its script exists and, for a concept that shows
  something, a certified demonstration is approved. The API exposes the missing
  pieces as `ready_blockers`; the UI names them ("Needs script", "Needs
  demonstration") instead of showing a false "Ready".
- Preparing a demonstration is one action that calls the real workshop
  generation, never a mock. A generated page must pass the deterministic gates
  (one file, a real control, a computed visible result, no external resource,
  no dangling element reference) before it can be approved.

## BD. Evidence

- Capture the lead and the list at 1440×900 and 390×844, light and dark, with
  real ideas: at least one with a demonstration and at least one without.
- Inspect the images for congestion, repeated lines, mono-label noise and a
  primary action that is not obvious. A feed that looks like an admin table is
  not done.

---

# Part 14 — Offline truth and honest machine state (skill v11.1, 2026-12-19)

Parts 1–13 govern the interface. Part 14 governs what the interface must claim
when the machine — or its intelligence — is not available. Triggered by
Mission 032.2. A surface that only works with a live model, or that reports a
queued job as a result, is not done.

## BE. Settings is organised by the creator's task

- Sections, in order: **Workspace, Intelligence, Recording, Editing, Daily
  discovery, Performance, Advanced.**
- Diagnostic detail, source adapters, gateway quotas and the admin link list
  live under **Advanced**, collapsed by default. A creator is never asked to
  configure infrastructure they do not understand.
- **Intelligence** shows the real provider state in plain words: *Local
  intelligence ready*, *Local intelligence not configured*, *Optional remote
  intelligence available*, *Waiting for computer resources*. It always carries
  a standing **"Basic editing available without AI"** badge, names the selected
  provider and its real capabilities, and offers a **real** connection test that
  runs one small prompt. It states that footage is processed on the own
  computer and that a remote provider is optional and never uploads without
  authorization.
- **Performance** explains the existing policies (Battery saver, Balanced,
  Performance, Hybrid, Manual) in creator language, with measured free memory,
  load, power and the last deferral reason. Raw scheduler stages are hidden.

## BF. Machine state is derived, honest and actionable

- A recording's analysis state is derived from the **real durable job** plus the
  real execution mode — never from a spinner. The vocabulary: *Analyzing your
  footage*, *Waiting for available resources*, *Connect intelligence to
  continue*, *Basic analysis complete*, *Advanced analysis unavailable*,
  *Ready to edit manually*.
- A queued job is **never** presented as an active operation or as a result.
  The transcript/moment panel renders only when results exist; a silent take is
  labelled "No speech was detected", not as a failure.
- The state is shown **on arrival** for a recording that was already analysed;
  the creator never has to press anything (or refresh) to see it.
- A missing provider is a connection state with a recovery action, not an error
  dialog. Editing is always offered as the next action.

## BG. Media truth in every image

- Every deterministic media operation (probe, metadata, thumbnail, waveform,
  scene change) must run in the image that serves it. A missing dependency that
  turns a waveform into HTTP 500 is a release blocker, not a cosmetic issue.
  Prefer the standard library over adding a package for a max over samples.
- An overlay is sized against the canvas the treatment will **actually**
  produce. Sizing a 9:16 title with a 16:9 ratio is a defect.

## BH. Evidence

- Certify the offline path with the generative provider genuinely unrequired:
  import original footage, probe it, edit, render, export a playable file.
- Capture Settings at 1440×900 and 390×844, light and dark, with a paired
  computer and (by reasoning over the code paths) without one.
- Report the exact provider reality: which local providers are reachable, which
  are not, and whether any remote provider is configured. Never claim a provider
  is available because one exists on the machine but is not configured.

## BJ. A prepared demonstration is about the creator's idea

- Automatic preparation reads the idea's real fields. A creator's own idea has an
  empty `concept` and its brief in `angle`; passing the empty concept asks the
  model for a demonstration of nothing and it answers with an unrelated page.
- A schema-less model call asks for an **artifact** (a demonstration page). The
  reply is the artifact, verbatim. Parsing it as JSON — where the first `{` is
  CSS — turns a real generation into "the model is unavailable".
- A validation gate must recognise every real write to the result element.
  `innerHTML` composes a rich result; assigning an empty string is a clear, not
  content, and the nine-identical-tiles sketch still fails.

## BK. Library opens the real project

- A library row links to the project it belongs to, never to a generic board.
  The recordings read carries the idea it is attached to; a take that was never
  attached says so and stays an import candidate.
- Each row shows a readable status and the one next action. No second
  project-management system.

## BL. Mobile editor and floating controls

- The inspector is reachable at 390 px: a tool tap opens a bottom drawer with the
  same panels as the desktop column. The primary export action stays visible.
- A fixed floating control must not sit over a focused field on a phone, where
  the keyboard shrinks the visual viewport but `position: fixed` does not move.
  Hide it while a field is focused. Page content reserves bottom clearance on
  small screens.
- No horizontal overflow on an ordinary phone viewport; no clipped primary
  button.

## BM. Preparation status is real

- A preparation action reports its durable state — queued, running, done,
  blocked, failed — with the actual reason and elapsed time measured from the
  row's own timestamps. A model cold start is not a failure; a validation failure
  after three attempts is, and says which gate.
- Completion is never asserted from a timeout. A real preparation is verified by
  fetching the stored artifact and validating it.

## BN. Export downloads are real downloads

- An export control carries the `download` attribute and the proxy forwards
  `content-disposition`, so the browser saves the file instead of navigating the
  editor away. Verify with a real browser download event, not an HTTP 200.

## BI. Skill evolution

- v11.2.0 (2026-12-19): Part 14 extended with the Mission 032.3 verified
  findings — a demonstration is about the creator's idea, a schema-less artifact
  is returned verbatim, Library opens the real project, the mobile editor and its
  floating controls, real preparation status, and real export downloads.
  Parts 1–13 remain in force.
- v11.1.0 (2026-12-19): added Part 14 — Settings organised by the creator's
  task, honest derived machine state, media truth in every image, and the
  offline evidence denominator. Parts 1–13 remain in force. Triggered by
  Mission 032.2.
- Current version: **11.2.0**.

