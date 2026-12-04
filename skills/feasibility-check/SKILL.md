---
name: Feasibility check
version: 1.0.0
summary: Estimates production difficulty and recording effort for THIS creator from archetype, task length, repeats and owned gear.
model: none
---

# Feasibility check

`feasibility-check` · v1.0.0 · none.

## What it decides

How hard a concept is to film for this creator. `api/app/playbook.py:estimate_effort` starts from the archetype baseline and raises it for long or repeated work, multi-day needs and gear the profile does not list.

## Inputs

candidate, creator, topic

## Outputs

{difficulty, effort, recording, reasons, needs}

## Model routing

none

## Evidence requirements

creator equipment, production_resources, format; the concept text

## Validation rules

the model's own estimate can only raise the level, never lower it below the evidence

## Failure handling

no archetype gives a moderate baseline with the reason stated

## Known limitations

a labelled heuristic from text and profile fields, not a production quote.

## Success metrics

effort distribution, needs list

## Fixtures

tests/unit/test_playbook_opportunities.py, tests/unit/test_production_flow.py

Code target: `app.playbook:estimate_effort`.
