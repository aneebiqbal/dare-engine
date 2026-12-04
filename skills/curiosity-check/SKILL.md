---
name: Curiosity check
version: 1.0.0
summary: Rejects curiosity manufactured by phrasing alone
model: none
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
