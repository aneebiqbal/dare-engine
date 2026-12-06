# Round 4 — agent F contracts (skills #7, creative memory #2)

All callers must degrade gracefully: wrap imports/calls in
`try/except (ImportError, AttributeError, KeyError, Exception)` and fall back to
existing behaviour.

## #7 Skills — `app.skills`

```python
from app import skills
out = skills.run(name: str, inputs: dict, ctx: dict | SkillContext) -> dict
# ctx keys: user_id, channel_id, run_id, purpose ("production"|"evaluation"|"test"|"manual"),
#           mode ("strict" default | "observe"), params_override (evaluation only), record (bool)
skills.run_or(name, inputs, ctx, direct: Callable[[], dict]) -> dict   # existing call sites
skills.register(name, fn, manifest: dict | None = None, owner="C"|"D"|"E"...) -> Skill
```

Errors (all subclass `skills.SkillError`): `SkillUnavailable`,
`SkillInputError`, `SkillOutputError`, `SkillBudgetExceeded`,
`SkillPermissionError`, `SkillInsufficientEvidence`. How to write one:
docs/skills-authoring.md.

Registered now: candidate-qualification, claim-validation, clip-scoring
(media worker), curiosity-check, fact-check, feasibility-check,
freshness-check, originality-check, preference-learning, title-validation.

HTTP:

| Method | Path | Who | Returns |
| --- | --- | --- | --- |
| GET | `/skills?days=30` | signed in | `{items: [{name, version, active_version, description, runtime, owner, implementation, call_sites, allowed_tools, evidence, model, budget, failure, params{defaults,bounds}, validation, metrics, status:"operational", stats: {production: S, evaluation: S, …}, last_error, versions[]}], not_built: [{name, status:"not built", reason}], stats_source, window_days, recorder}` with `S = {count, ok, failed, insufficient_evidence, weak, interrupted, success_rate, p50_ms, p95_ms, last_run_at, provider_calls}` (null when count = 0) |
| GET | `/skills/{name}` | signed in | the item + `recent_executions[25]`, `versions[20]` (with proposal/evaluation/review), `benchmark{cases,train,eval,problem}` |
| GET | `/pipelines` | signed in | unchanged + `skills` (same object as `GET /skills`) |
| POST | `/admin/skills/{name}/evaluate` | admin | eval-split result for the active version |
| GET | `/admin/skills/improvement?days=30` | admin | `{items: [{skill, needs_improvement, reasons[], tunable, integrity_critical, health, feedback_signals, feedback_misses[]}]}` |
| POST | `/admin/skills/{name}/proposals` | admin | `{proposed, version, status: candidate|rejected, summary{active_eval_accuracy, candidate_eval_accuracy, eval_cases, train_cases, feedback_cases, train_accuracy_before/after}, review{checks[], passed, requires_owner_approval}, analysis, changed}` |
| POST | `/admin/skills/{name}/versions/{v}/activate` | admin, body `{"confirm": true}` | `{active_version}`; 409 unless status=candidate and review passed |
| POST | `/admin/skills/{name}/versions/{v}/reject` | admin | |
| POST | `/admin/skills/{name}/rollback` | admin | previous active (or manifest baseline) applies again |

## #2 Creative memory — `app.creative_memory`

```python
retrieve(channel_id, purpose, topic=None, limit=8, user_id=None) -> list[{kind, text, weight, source}]
#   purpose: ideation | script | packaging | production | research; limit capped at 12; never raises ([])
#   kind ∈ liked_pattern, rejected_pattern, preference, audience_question, production_note,
#          open_opportunity (+ useful_research, only for purpose script/research)
record_signal(user_id, channel_id, idea_id, signal, note=None, idea=None) -> dict
#   signal ∈ more_like_this, less_technical, funnier, more_surprising, easier_to_record,
#            too_generic, too_difficult, different_direction, not_my_audience, liked, rejected,
#            archived, selected_title, selected_thumbnail, script_edited, recorded, published
#   -> {signal, learned: bool, version, items[], deltas{}} ; learned=false (with reason) when
#      learning is off or there is nothing to learn (e.g. script_edited without a note)
remember(user_id, channel_id, kind, text, source="...", topic=None, weight=0.5)
#   for C (audience_question, useful_research), D/I (open_opportunity, production_note)
prompt_block(items) -> str   # the lines a prompt reads ("" when empty)
```

Already wired: research ideation (`steer["memory"]` → `steer_prompt`), the
idea feedback route, and idea edits (archive, choosing an alternative title,
script edit, production_status recorded/published).

Not wired (owners call `record_signal` from their own code or UI via the
feedback route): thumbnail selection (`selected_thumbnail`, note = what was
chosen), packaging-title selection when it is not an `alternative_titles`
entry, publication outcomes the creator reports (`published`, note = the
outcome text; never invent numbers).

HTTP (signed in; channel must belong to the user):

| Method | Path | Body / query | Notes |
| --- | --- | --- | --- |
| POST | `/ideas/{id}/feedback` | `{"signal": "...", "note"?}` | lightweight action; idea status unchanged → `{idea, memory}` |
| POST | `/ideas/{id}/feedback` | `{"reason": personalization.REASONS, "note"?}` | unchanged rejection + `memory` |
| GET | `/me/memory?channel_id=` | | `{version, learning_enabled, weights[{key,value,text}], items[], versions[], recent_signals[], kinds, actions[{signal,label}], bounds}` |
| GET | `/me/memory/retrieve?purpose=&topic=&channel_id=&limit=` | | exactly what a stage would read + `prompt_block` |
| POST | `/me/memory/items` | `{channel_id?, kind, text}` | creator-authored item |
| PATCH | `/me/memory/items/{id}` | `{text?, weight?, kind?}` | marks `edited` |
| DELETE | `/me/memory/items/{id}` | | soft delete, new version |
| DELETE | `/me/memory/weights/{key}?channel_id=` | | forget one learned preference |
| POST | `/me/memory/rollback` | `{channel_id?, version}` | restores items + weights of that version as a new version |
| POST | `/me/memory/learning` | `{channel_id?, enabled}` | learning off → signals logged, nothing learned or retrieved |

## UI components (H mounts)

- `web/components/skills/skills-panel.tsx` — `<SkillsPanel admin?: boolean />`:
  registered skills with real stats, versions, "not built" list, admin
  proposal/activation actions.
- `web/components/learning/feedback-chips.tsx` — `<FeedbackChips ideaId
  onRecorded?={(memory) => …} compact? />`: the nine lightweight actions.
- `web/components/learning/memory-view.tsx` — `<MemoryView channelId? />`:
  inspect, edit, delete, forget a preference, roll back a version, learning on/off.
- `web/components/learning/learning-api.ts`, `web/components/skills/skills-api.ts`:
  typed clients (use `dashboardRequest` from `web/lib/dashboard-api.ts`).
