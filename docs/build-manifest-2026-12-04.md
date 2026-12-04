# Parallel build contracts — 2026-12-04

Working spec for the ten-agent build. Every agent owns the files listed under
"Owns" and MUST NOT edit any file outside that list. Integration files
(`api/app/main.py`, `web/lib/api.ts`, `web/components/shell.tsx`,
`web/components/ui.tsx`, `web/app/layout.tsx`, `api/app/migrations/*`) are
owned by the principal architect and wired after the agents land.

## Repo facts you must match

- Python 3.11+, FastAPI. Router modules live in `api/app/*.py`, each exposing
  `router = APIRouter(tags=[...])`. Auth: `from .users import current_user`;
  handlers take `request: Request` and call `current_user(request)` first.
- DB: `from . import db`; `with db.session() as conn:` then
  `with conn.cursor() as cur:` (psycopg3). Migrations in
  `api/app/migrations/NNNN_name.sql`, applied in filename order by
  `db.migrate()`. Next free number is **0090**.
- Models: `from .ai import run_ai` →
  `run_ai(user, page, kind, system, prompt, schema, model=None, durable=False)`
  returns `(result, fallback)`. Never raises. Use
  `settings.creative_model or settings.script_model` for creative work.
- Web: Next.js App Router, TypeScript, Tailwind. Client components in
  `web/components/*.tsx`; data helpers in `web/lib/*.ts`. UI primitives in
  `web/components/ui.tsx` (`Button, Card, Badge, Input, Textarea, Field,
  Dialog, Tabs, Notice, Progress, Stat, EmptyState, useToast, Eyebrow`).
  Icons: `<Icon name="..." size={15}/>` from `web/components/icons.tsx`.
  HTTP client: `web/lib/api.ts` exposes `get<T>(path)`, `post<T>(path, body)`,
  `del<T>(path)` and a big `api` object.
- Style: dark graphite + burnt coral accent. `--accent`, `--surface`,
  `--surface-2`, `--border`, `--muted`, `--text`, `--danger`, `--success`.
  Radius `rounded-md`/`rounded-sm`; rings via `ring-surface` class; shadows
  `shadow-float`. Motion `transition duration-200 ease-out`.

## Agent 1 — UI: global assistant dock + Creative Lab

Owns:
- `web/components/assistant-dock.tsx` (new)
- `web/lib/assistant-api.ts` (new)
- `web/app/lab/page.tsx` (new)
- `web/components/lab.tsx` (new)

Exports required:
- `export function AssistantDock()` — a fixed bottom-right launcher button +
  dialog panel. Self-contained (own state, own fetch). Must work on every page.
  Posts to `/assistant/chat`, renders the reply, offers suggestion chips
  ("Suggest topics", "Research this topic", "Make it funnier"). Calls
  `window.dispatchEvent(new CustomEvent("clipdesk:assistant", {detail}))` on
  send so pages can react.
- `assistant-api.ts`: `assistantChat(text: string, context?: Record<string, unknown>)`,
  `assistantHistory()`, typed responses.
- `lab/page.tsx`: route `/lab` rendering `<LabWorkspace/>`.
- `lab.tsx`: `LabWorkspace` — loads concepts for a topic, shows 4–5 cards with
  mechanism/humor/twist/payoff, feedback buttons (`More like this`, `Funnier`,
  `Easier to record`, `Too generic`, `Archive`), a "Research again" button that
  calls the research endpoint with a different steer, and an "Open script"
  link to `/research/ideas/{id}`. Empty and error states required.

Do NOT edit `shell.tsx`; the architect mounts `<AssistantDock/>`.

## Agent 2 — Skill hierarchy + registry manifest

Owns:
- `skills/<name>/SKILL.md` (new dirs, ~20 skills)
- `skills/registry.json` (new)

Registry JSON schema (the architect's scanner reads this):
```json
{"version": 1, "skills": [{"id","name","version","summary","model",
"code","evidence","budget","validation","failure","fixtures","metrics"}]}
```
Each `SKILL.md` starts with YAML front matter: `---\nname: ...\nversion: ...\n---`
then sections: What it decides, Inputs, Outputs, Model routing, Evidence,
Validation, Failure behaviour, Limitations. Skill ids to create:
creator-intelligence, competitor-intelligence, audience-discovery,
research-planning, source-retrieval, evidence-verification, trend-discovery,
topic-discovery, opportunity-discovery, creative-invention, humor-development,
curiosity-design, twist-design, originality-check, feasibility-check,
creative-criticism, title-generation, thumbnail-direction, storytelling,
scriptwriting, scene-direction, fact-checking, production-planning,
editing-intelligence, short-form-adaptation, publishing, preference-learning,
skill-evaluation.
Keep the five existing skills intact; add their entries to `registry.json`
too. `code` must point at a real file/function (use `api/app/*.py`).

## Agent 3 — Research: competitor intelligence + audience problem map

Owns:
- `api/app/competitor_intel.py` (new)
- `api/app/audience_problems.py` (new)
- `tests/unit/test_competitor_intel.py`, `tests/unit/test_audience_problems.py`

Endpoints:
- `GET /intel/competitors?channel_id=` → evidence-backed editorial profiles.
- `POST /intel/competitors/refresh` → enqueues a bounded research run.
- `GET /intel/audience-problems?topic_id=` → audience problem map.
Deterministic analysis of stored evidence records (no fabricated analytics:
never invent CTR, retention, revenue, audience overlap). Reuse
`api/app/intelligence.py` helpers only via import; do not modify that file.
Tests must pass with `.venv/bin/python -m pytest tests/unit -q -k competitor`
and `-k audience`.

## Agent 4 — Creative invention lab

Owns:
- `api/app/invention.py` (new)
- `tests/unit/test_invention.py`

Endpoints:
- `POST /lab/invent` `{topic_id, mode?, steer?}` → `{run_id}` (enqueue on the
  existing jobs queue as a new kind `LAB_INVENT`; reuse `api/app/jobs`-style
  enqueue pattern from `research_worker.py`).
- `GET /lab/runs/{run_id}` → status + concepts.
Six specialists (inventor, comedy writer, storyteller, audience strategist,
critic, producer) as prompt roles over one model runtime. Ten mechanisms
(unexpected combination, role reversal, absurd constraint, before/after,
funny misunderstanding, simple invention, playful challenge, technology
behaving unexpectedly, everyday frustration, hidden discovery, surprising
explanation, unexpected ending). Generate a pool of 10–16 then select 4–5
by originality, audience appeal, clarity, humor potential, curiosity, visual
potential, payoff, ease of production, channel alignment, evidence quality.
Reject boring/generic/repetitive with a written reason. Deterministic critic
must reject broad subjects. Concept fields: title, premise, audience, reason,
problem, originality, humor_mechanism, twist, visual_direction, payoff,
effort, resources, evidence_ids.

## Agent 5 — Storytelling + production book

Owns:
- `api/app/storytelling.py` (new)
- `api/app/production_book.py` (new)
- `tests/unit/test_storytelling.py`

Endpoints:
- `POST /story/treatment {idea_id}` → full idea artifact: 3 title/thumbnail
  combos with composition notes, humor/twist beats, scene plan with purpose,
  duration, say/show/action/camera/B-roll/editing/sound per scene.
- `GET /production/book/{idea_id}` → PDF (reuse `api/app/pdf.py` FPDF setup;
  do not modify `pdf.py`). Production book = creative direction, premise,
  viewer promise, title/thumbnail alternatives, equipment checklist,
  preparation, narration, scene instructions, shot list, editing plan, Shorts,
  description, fact-check status, sources. English + Urdu RTL.
Narration must be short spoken beats, not paragraphs.

## Agent 6 — Evaluation + security certification

Owns:
- `benchmarks/invention_bench.py` (new)
- `benchmarks/skill_eval.py` (new)
- `tests/unit/test_skill_registry.py`
- `tests/security/test_agent_surface.py`

Evaluate: audience relevance, originality, humor, curiosity, clarity, visual
potential, twist quality, feasibility, script naturalness, accuracy,
title/thumbnail alignment. Measure time-to-first-evidence, time-to-first-idea,
time-to-script, failure rate, duplicate premise rate. Benchmark physical
concurrency before raising it (1 vs 2 concurrent inference requests). Security:
prove no new endpoint skips `current_user`, no SQL string interpolation of
request input, no credential logging, no destructive action without auth.
Report real numbers only; never fabricate.

## Definition of done for every agent

1. Your files are the only files changed (`git status --porcelain`).
2. `.venv/bin/python -m py_compile <your .py files>` clean.
3. Targeted pytest passes (or you added the test and it passes).
4. TS agent: `cd web && npx tsc --noEmit` reports no error in your files.
5. Reply with: files changed, line counts, endpoints added, test results,
   known limits. No planning prose.
