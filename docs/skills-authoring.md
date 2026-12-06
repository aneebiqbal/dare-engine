# Authoring an executable skill

A skill is one pipeline decision you can version, validate, budget, measure
and (within declared bounds) improve: a manifest plus a Python function.
`app.skills.run(name, inputs, ctx)` executes it; every call writes one
`skill_executions` row (migration 0096). The Pipeline Center (`GET /skills`,
`GET /pipelines` → `skills`) shows only registered skills, with measured
statistics. A directory without an executable implementation is listed as
"not built", never as operational.

## 1. Write the function

```python
# api/app/my_module.py
def check_hooks(inputs: dict, ctx) -> dict:
    limit = ctx.params["max_words"]          # a declared, bounded parameter
    results = [{"hook": h, "ok": len(h.split()) <= limit} for h in inputs["hooks"]]
    ctx.metrics.update({"checked": len(results)})   # stored with the execution
    return {"results": results}
```

The context gives you: `ctx.params` (active version's parameters),
`ctx.use_tool("model")` (refused unless the manifest allows it),
`ctx.charge(provider_calls=1, tokens=…)` (call *before* a model/provider call;
raises `SkillBudgetExceeded` past the budget), `ctx.model_for()` (routing hint
resolved from settings), `ctx.remaining()` (seconds left in the time budget),
`ctx.metrics` (what to record), `ctx.user_id/channel_id/run_id/purpose`.

Raise to fail. Return an honest "insufficient evidence" output rather than a
fabricated pass. Never read secrets, write files or change permissions in a
skill.

## 2. Write the manifest

`skills/<name>/skill.json` (copied into the API image as /app/skills):

```json
{
  "name": "hook-length",
  "version": "1.0.0",
  "description": "Rejects spoken hooks too long to say in the first 3 seconds.",
  "implementation": "app.my_module:check_hooks",
  "call_sites": ["api/app/scripts.py write_hooks"],
  "input_schema":  {"type": "object", "required": ["hooks"], "properties": {"hooks": {"type": "array", "items": {"type": "string"}}}},
  "output_schema": {"type": "object", "required": ["results"]},
  "allowed_tools": [],
  "evidence": {"required": false},
  "model": {"required": false, "settings": [], "hint": "deterministic"},
  "budget": {"max_seconds": 1, "max_tokens": 0, "max_provider_calls": 0, "enforce": "pre_call"},
  "failure": {"on_error": "raise", "on_invalid_output": "raise", "fallback": "…"},
  "params": {"defaults": {"max_words": 12},
             "bounds": {"max_words": {"type": "integer", "min": 6, "max": 20}}},
  "validation": {"fixtures": "eval/cases.jsonl", "metric": "accuracy"},
  "metrics": ["checked"],
  "improvement": {"feedback_signals": [], "min_failures": 3, "window_days": 30}
}
```

Required: `name, version, description, input_schema, output_schema,
allowed_tools, evidence, model, budget{max_seconds,max_tokens,max_provider_calls},
failure`. Every default param needs bounds. Tools must be one of
`model, evidence_store, web_search, memory_read, memory_write`.
`evidence: {"required": true, "field": "records", "min_items": 1,
"on_missing": "run"|"refuse"}` — "run" records `insufficient_evidence`,
"refuse" raises. `"integrity_critical": true` excludes a skill from automatic
improvement (claim/fact checking).

Parameter types the improvement pipeline may change: `number`/`integer`
(min/max/step), `text` (max_length), `string_list` (max_items, max_length),
`examples` (max_items, max_length), `enum` (values). Nothing else — never code,
tools, evidence, model, budget or failure policy.

Also add `skills/<name>/SKILL.md` with Agent Skills frontmatter:

```markdown
---
name: hook-length
description: Rejects spoken hooks too long to say in the first 3 seconds.
---
# Hook-length skill
What it decides, code location, failure behaviour, known limitations.
```

## 3. Register it

Either list it in `app/skills/builtin.py:BUILTINS` (with the pointer in the
manifest), or register from your own module at import time:

```python
try:
    from app import skills
    skills.register("hook-length", check_hooks, owner="E")   # manifest from skills/hook-length/skill.json
except Exception:   # skills package or manifest not deployed: plain calls still work
    pass
```

`register(name, fn, manifest=dict)` also accepts an inline manifest (tests).

## 4. Call it

New code: `skills.run("hook-length", {"hooks": hooks}, {"user_id": uid, "run_id": rid})`
(strict: invalid input/output raises `SkillInputError`/`SkillOutputError`).

An existing call site whose behaviour must not change:

```python
out = skills.run_or("hook-length", {"hooks": hooks}, ctx,
                    lambda: {"results": legacy_check(hooks)})
```

`run_or` uses observe mode (schema violations are recorded, not raised; the
function's own output is returned) and calls the lambda only when the skill
is not registered — the work never runs twice. Exceptions from the function
propagate exactly as before; `RemotePending`/`RunCancelled`/`RunBudgetSpent`
are recorded as `interrupted`, not as failures.

## 5. Benchmark it

`skills/<name>/eval/cases.jsonl`, one JSON object per line (`//` comments
allowed):

```json
{"id": "hook-train-01", "split": "train", "input": {"hooks": ["…"]},
 "checks": [{"path": "results.0.ok", "op": "equals", "value": false}],
 "tags": ["safety"], "label_source": "who labelled it"}
```

Ops: `equals, not_equals, length, min_length, contains, in, sign, truthy,
falsy`. Keep train and eval inputs disjoint (a unit test enforces it). The
eval split is never used for optimisation; `safety` cases must pass for any
candidate. Say who labelled the cases; never present agent labels as owner
feedback.

## 6. Tests

Add a unit test next to `tests/unit/test_skills_runtime.py`. Unit tests never
write execution rows (the recorder is off under pytest).
