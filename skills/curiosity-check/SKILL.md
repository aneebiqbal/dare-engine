---
name: curiosity-check
description: Rejects curiosity manufactured by sensational phrasing alone (and invented 'I tried' experiences) before candidates consume script budget.
---

# Curiosity-check skill

`curiosity-check` · v1 · deterministic, no model call.

Rejects curiosity manufactured by phrasing alone — a title that only works
because of a sensational opener, with no specific question or unknown behind
it. Runs inside the `ideate` pipeline stage, right after candidate
generation, before `critique`/`gate` ever see the rejected ones.

| Field | Value |
| --- | --- |
| Code | `api/app/intelligence.py:curiosity_gate(candidates)` |
| Input | `list[dict]` — candidate concepts, each with `title`/`angle` |
| Output | `(kept: list[dict], rejected: list[dict])`; rejected items carry `rejection_reason: "sensational_without_substance"` |
| Model requirement | none — pure regex/structure check |
| Timeout / budget | negligible; runs once per `ideate` call, not per candidate round-trip |
| Retry policy | none needed; deterministic and idempotent |
| Failure behavior | cannot fail in a way that produces a false positive — a regex miss just means nothing is rejected, never a fabricated rejection reason |
| Fixtures | `tests/unit/test_agent_control.py::test_curiosity_gate_*` |

Rule the code enforces regardless of future tuning:

- A title or angle opening with a banned sensational pattern (`you won't
  believe…`, `nobody tells you…`, `this changes everything…`, `the truth
  about…`, `i tried…`) is rejected **unless** what follows the opener still
  names a specific number or a question-shaped detail (`why`, `how`, `what`,
  `when`, `which`, `who`) — the exact bar `TITLE_CHECK` already holds every
  ideation candidate to (`intelligence.py`), not a new, separate standard.
- A title with no sensational opener is untouched here — a merely generic
  title (no number, no question) is a different gate's job
  (`explain_quality`'s `GENERIC_TOPIC`), not this one's.

Not yet built: a model-assisted curiosity *score* (does the premise honestly
sustain interest through a full narrative) — today this is a hard reject
filter only, not a 0–10 rubric like `clip-scoring`'s. Extend here, don't add
a second curiosity checker elsewhere.

## Executable skill (round 4)

This skill is registered in `app.skills` and executes through
`app.skills.run("curiosity-check", inputs, ctx)` — input/output JSON-schema validation,
declared budget and tools, and one `skill_executions` row per call (version,
outcome, duration, model, usage). Manifest: [`skill.json`](skill.json)
(implementation pointer `app.skills.builtin:curiosity_check`). Benchmark: `eval/cases.jsonl` (train/eval split).
Statistics: `GET /skills` and the Pipeline Center.

Known limitation (kept as a failing benchmark case, `curiosity-train-03`): a
Title-Cased remainder after an opener ("The truth about Premiere Pro's Auto
Reframe") is not recognised as a named subject by `creative.names_subject`,
so an honest, specific title is rejected. Tunable parameter
`extra_sensational_openers` (bounded list) can only add rejections.
