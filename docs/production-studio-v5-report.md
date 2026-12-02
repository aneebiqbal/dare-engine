# Production Studio V5 — actual session report

Date: 2026-12-03 · Starting HEAD `e8183eb` (`main`) · Final HEAD `5f39ede`,
deployed to `clipdesk.bpulse.dev`.

This is a bounded pass against a 100-hour mandate. It is **not** a complete
production studio. Everything below is classified per the mandate; nothing is
claimed above what the evidence supports.

---

## 1. Starting truth (verified)

| Fact | Value |
| --- | --- |
| Repo `/production` | a 244-line read-only board (`web/components/production-board.tsx`) |
| `/production/[projectId]` | did **not** exist |
| Canonical production lifecycle | already on `video_ideas.production_status` (`idea → approved → assigned → preparing → ready_to_record → recorded → editing → review_required / changes_requested → ready_to_publish → published → learning → archived`), enforced in `api/app/ideas.py` with prerequisite checks |
| Clip/recording project | `projects` table + `api/app/projects.py` (derived execution stage from real artifacts) |
| Screenshots supplied | show a richer Production UI than this repo contains — that UI is deployed/elsewhere, **not** in this tree. This session did not assume it exists here. |
| Baseline unit suite | 574 passed, 2 skipped (at `e8183eb`) |

A migration adding a second `production_status` to `projects` was written,
tested on a throwaway database, then **reverted**: it would have created the
competing production model the mandate forbids. The canonical lifecycle stays
on `video_ideas`.

## 2. What was completed

### 2.1 Creator access (defect)
`/projects` and `/platforms` were admin-only (`APIRouter(dependencies=[require_admin])`)
even though every route already scopes by the signed-in user or checks ownership.
Every non-admin `/production` visit therefore rendered a 403 in the Projects
block, and creators could not change a clip's platform. The router is now
authenticated; `/admin/projects` remains the cross-user admin overview.
`IMPLEMENTED / UNIT_TESTED` (full suite).

### 2.2 Duplicate heavy execution (defect)
`POST /projects/{id}/queue` inserted a `run_project` job with a fresh idempotency
key on every click, so a double-click enqueued two analysis jobs. It now checks
for an active job for that project first. `IMPLEMENTED / UNIT_TESTED`.

### 2.3 Project command center (new route)
`/production/[projectId]` now exists (`web/components/production-project.tsx`):
real derived stage, deterministic next action, a progress rail built from the
actual stage index, deliverables from real clip/candidate counts, and
Recording / Editing / Shorts / Publish sections. It polls only while work is in
flight. `/production` links each project row to it. `IMPLEMENTED`; `tsc` and
production build clean. Not browser-verified.

### 2.4 Approved idea → production (mandate §8)
`POST /projects/from-idea` creates, or returns the existing, canonical project
for an approved idea and records `idea_id`, `idea_version`, `script_version` and
`channel_id` (migration `0068_production_link.sql`). A partial unique index on
`idea_id` makes repeated clicks idempotent. The Production board's approved ideas
call it and open `/production/{projectId}`; the approved version is preserved so
a later AI revision cannot silently overwrite it. This is a link, not a second
lifecycle — the canonical lifecycle stays on `video_ideas`.
`IMPLEMENTED / UNIT_TESTED` (migration verified on existing + fresh DBs).

### 2.5 Defect repairs from the independent frontend audit
- Project deletion confirms before destroying.
- A failed poll keeps the last good list (projects page, director workspace)
  instead of wiping it.
- Studio clip start/end are validated before generate.
- Generate is no longer inert when the legacy mission pool is empty (the API
  auto-selects).
- The file input clears after upload.
- Generate / re-render surface a timeout instead of spinning silently.

`IMPLEMENTED`; `tsc` + build clean.

## 3. Verification performed

| Gate | Result |
| --- | --- |
| `pytest tests/unit` (combined tree) | **590 passed, 2 skipped** |
| Commit `794a3b5` in a throwaway worktree | **574 passed, 2 skipped** |
| `tsc --noEmit` | 0 errors |
| `npm run build` | exit 0 |
| Production deploy | `clipdesk.bpulse.dev` at `5f39ede`; `/api/healthz/ready` 200; pm2 api+web online |
| SocialCrawl | enabled, vault key present, balance 100 credits, 0 used |
| Migration (reverted) | applied on an existing DB and a fresh DB, constraint present |

No owner-database change, no live provider call, no browser journey.

## 4. Not done (mandate §43 checklist is not met)

The following remain unrealized or unfinished: a production overview that
answers "what should I record today" from real state; manual project creation
from an approved idea as a canonical project row; scene-by-scene editing with
version relationships; a teleprompter; the DaVinci handoff; a dedicated
recording workspace with real capture; asset organization; thumbnail/packaging
studio; the five PDF export types; the production calendar; learning from
publication outcomes. The existing `create.tsx` already covers part of the
script/recording/publishing surface and was reused rather than rebuilt.

## 5. Blockers / owner-dependent

- Real recording → transcription → clip → render certification needs the owner's
  media and the local worker; not run here.
- PDF visual inspection requires rendering real pages; not run here.
- The richer UI in the supplied screenshots is not in this repository; reconciling
  the deployed app with this tree is owner work.
