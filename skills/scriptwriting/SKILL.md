---
name: Scriptwriting
version: 1.0.0
summary: Evidence plan to complete script to production package to claim review.
model: script_model
---

# Scriptwriting

`scriptwriting` · v1.0.0 · script_model.

## What it decides

Whether a complete, recordable script exists for a candidate. `api/app/intelligence.py:write_script` plans the facts, generates the script, assembles the package and runs claim review.

## Inputs

user, topic, candidate, records, creator, plan, instructions, progress/resume

## Outputs

{script, claims, plan, plan_fallback, error, words, flagged}

## Model routing

settings.script_model; the plan may use settings.verify_model

## Evidence requirements

validated facts and labelled records

## Validation rules

claim review; unsupported claims are flagged and block approval

## Failure handling

no complete script returns a real error; unsupported claims are flagged, not fatal to saving the idea

## Known limitations

the package's judgement fields may be pending until a small fill call.

## Success metrics

words, flagged claims, plan fallback rate

## Fixtures

tests/unit/test_scripts.py, tests/unit/test_claim_resolution.py

Code target: `app.intelligence:write_script`.
