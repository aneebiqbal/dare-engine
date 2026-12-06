# Round 4 / agent G contracts (performance, routing, orchestration)

All additive. Callers degrade gracefully when a field is absent.

## 1. Model-call routing (`api/app/remote_inference.py`)

- `ROUTES[kind] = (tier, why)`, tier `small` or `heavy`; unknown kinds are `heavy`.
- `route_for(kind, requested=None) -> {tier, model, preferred, num_ctx, fallback, why}`.
- `routing_table() -> [{kind, tier, preferred, why}]` (also in `GET /me/execution/routing`).
- A job routed to the small model keeps `payload.model` = the text model (older
  devices run that) and adds `payload.route = {tier: "small", preferred, num_ctx, fallback}`.
- `WORKER_SMALL_MODEL` empty (default) = no job is ever routed small.
- A new model-call kind that is classification / query planning / a short
  structured transformation: add it to `ROUTES` as `small` only with a fixture
  check (benchmarks/models/bench.py `quality` section shows the pattern).

## 2. Device claim (`POST /worker/jobs/claim`)

- Request may carry `resident: [model names]` (client v4 sends what `ollama ps` shows).
- Order: priority, then residency (a job naming a non-loaded model waits at most
  `scheduler.RESIDENCY_AGING_SECONDS` = 45 s), then owner, then oldest run.
- Device result `usage.route = {tier, used: preferred|fallback, why}` for routed jobs.

## 3. Stage budget (`research_runs.counters.stage_budget`)

```json
{"budget_seconds": 600, "current": "invention", "active_s": 251.3,
 "current_remaining_s": 78.7,
 "phases": [{"key": "context", "label": "Context, plan and first evidence",
             "start_s": 0, "ceiling_s": 90, "entered_s": 0.0, "left_s": 41.2,
             "state": "pending|running|done|over|skipped"}, ...]}
```

Phases: context (plan, retrieve, verify) 90 s; audience (demand, cluster, gap,
qualify) 210 s; invention (ideate, critique) 330 s; selection (gate) 420 s;
script (script, angle, validate, save) 600 s. Cumulative ceilings of ACTIVE
time, scaled for quick/deep budgets; env `RESEARCH_STAGE_CEILINGS`.
Also new: `counters.first_evidence_seconds`.

## 4. Execution snapshot (`GET /me/execution`, SSE `/me/execution/stream`)

Each workflow (research run) gains `stage_budget` (above), `milestones`
`{first_evidence_seconds, first_idea_seconds, first_script_seconds}` and `parks`.
The snapshot gains `pipelines`: `[{pipeline: {...}, steps: [...]}]` (section 5).

## 5. Pipeline hierarchy (`api/app/execution.py`, migration 0098)

- `POST /me/pipelines` `{kind, channel_id?, input?}` -> `{pipeline, steps}`;
  kind ∈ channel_intelligence | topic_research | video_development | editing | learning.
  Inputs: `interest_id`, `mode`, `run_id` (attach), `idea_id`, `pipeline_run_id`.
- `POST /me/pipelines/batch` `{kind, channel_id?, items: [input, ...]}` (≤ 10) -> `{batch_id, pipelines}`.
- `GET /me/pipelines` -> `{items: [{pipeline, steps}]}` (live parents are advanced on read).
- `POST /me/pipelines/{id}/{action}` action ∈ pause | resume | cancel | retry | guide | advance;
  body `{step?: key, text?: guidance}`. Retry is targeted: the step and its dependents;
  a failed research run is resumed from its checkpoint.
- Step: `{key, label, action, depends_on[], state: pending|running|paused|done|failed|
  skipped|cancelled|blocked, ref_type: research_run|channel_audit|idea_script|recording|
  pipeline_run|learning, ref_id, output, error, attempts}`.
