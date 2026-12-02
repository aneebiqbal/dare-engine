# Channel Intelligence Studio V2 — execution plan

Status: **IN PROGRESS** · Branch `product-reset-sprint` · P0 recovery remains gate.

Do not merge/push/deploy without authorization.

---

## 0. P0 gate (must stay green)

| Check | Required |
| --- | --- |
| Neon + `REMOTE_WORKER` + `DEPLOYMENT_ID=owner-neon` | yes |
| Worker under `aneeb@bpulse.dev` via LaunchAgent | yes |
| breakthroughPulse research can complete | yes (verified once: run `a7d639dc…`) |
| One heavy lease / fingerprint claim | yes |
| No second heavy worker under Admin on same Mac | enforce |

Known residual P0 issues:

- Legacy `research_topic` jobs (no capability / no deployment stamp) still appear on Neon from a **competing producer**. Current API only enqueues `research_topic.v2`.
- Compose project metadata may still list `docker-compose.cert.yml` even when the running API uses Neon — avoid `make up-cert` while owner Neon is intended.
- Research concurrency is 1; API recreate orphans `api-research-*` leases until reaped (`RESEARCH_STALE_SECONDS`, default 600). Fail orphans explicitly after recreates.
- Owner research-more resume (`7a75781a…` / run `d4841fd5…`) sits behind earlier queued aneeb `research_topic.v2` jobs.

---

## 1. Architecture rules

- Extend `creator_channels`, versioned persona/strategy, `channel_interests`, topics, research runs, ideas, dossiers.
- One durable queue (`research_worker` v2 + device heavy lease).
- No second channel schema, no second scheduler, no fake pipeline catalog entries.
- Provenance on profile fields: `USER_SELECTED` | `USER_SUPPLIED` | `AI_SUGGESTED` | `PUBLIC_CHANNEL_OBSERVED` | `RESEARCH_SUPPORTED` | `UNVERIFIED_HYPOTHESIS`.

---

## 2. Existing surface map (from repo exploration)

### Onboarding / channels

| Area | Primary files | Notes |
| --- | --- | --- |
| Wizard | `web/components/channel-wizard.tsx` | Multi niches + scenarios already; category still single |
| Onboarding API | `api/app/onboarding.py` | Categories → niches → questions → scenarios → persona + drafts |
| Channel CRUD | `api/app/creators.py` | `creator_channel_versions`; resolve/refresh YouTube |
| Interests | `api/app/channel_research.py` | Manual + curated suggest → `ensure_topic` → research |
| References | `api/app/references.py` | Not wired from wizard attach |

Gaps closed in foundation: persist `{value,provenance}` on save; `clearDraft` after create; `topics.channel_id` migration `0064`; workspace tabs; Pipeline Center projection.

### Research / learning / runtime

| Area | Primary files | Notes |
| --- | --- | --- |
| Pipeline | `intelligence.py` stages + `research_worker` v2 | Real executor |
| Events | `research_events.py` + poll UI | SSE exists, unused in web |
| Feedback | `ideas.py` + `personalization.py` | Bounded prefs; no strategy evolution UI |
| Deepen | `research_deepen.v2` | Separate from run-level “research more” |
| Dashboard/runtime | `dashboard.py`, `runtime_status.py` | Activity + devices |

Still missing for later slices: AI topic discovery job, learning-driven strategy diffs, first-ten plan, live inspector UX on channel page.

---

## 3. Delivery slices

### Slice A — Channel workspace shell — **STARTED**
Contextual tabs consolidating existing surfaces. Pipeline Center at `/settings/pipelines` (`GET /pipelines`).

### Slice B — Advanced onboarding multi-select
Replace rigid single-choice steps; searchable chips/cards; draft resume polish; planned vs attached YouTube.

### Slice C — Niche discovery + scenarios
Research-backed niche tree + 3–5 differentiated scenarios; compare/combine/edit.

### Slice D — Topic discovery + manual research UX
Bounded AI topic suggestions; Quick/Daily/Deep/Research more UX polish.

### Slice E — Script studio + Research more actions
Section rewrite, claim revalidation; deepen as intentional new jobs.

### Slice F — Preference learning + strategy evolution
Audit UI; proposed strategy diffs → new version on accept.

### Slice G — Pipeline Center live inspector
Wire `research_execution_events` + SSE into Pipeline Center / channel Research tab.

### Slice H — First-ten-videos plan
Optional coherent sequence from approved strategy.

---

## 4. File ownership

| Area | Touch |
| --- | --- |
| API onboarding / channels | `onboarding.py`, `creators.py`, migrations |
| Research | `channel_research.py`, `intelligence.py`, `research_events.py`, `research_worker.py` |
| Pipeline catalog | `pipeline_catalog.py` (projection only) |
| Learning | `personalization.py` + strategy version accept path |
| Web workspace | `channel-detail.tsx`, wizard, settings/pipelines |
| Runtime | `runtime_status.py`, worker_client, LaunchAgent docs |

---

## 5. Acceptance

Journeys A–I and checklist in the sprint brief. Certify on owner Neon app with paired Mac — not only isolated cert/test stacks.
