---
name: Skill evaluation
version: 1.0.0
summary: Reports real skill versions, code targets and execution counters. The dedicated benchmark evaluator is not built yet.
model: none
---

# Skill evaluation

`skill-evaluation` · v1.0.0 · none.

## What it decides

Which skills and pipelines are real and running. `api/app/pipeline_catalog.py:list_pipelines` catalogs real job kinds and live queue counts; `api/app/skill_registry.py` reads this registry and marks a missing code target MISSING.

## Inputs

request (authenticated)

## Outputs

catalog items with live status and execution counts; /skills/registry returns items plus active/missing counts

## Model routing

none

## Evidence requirements

real job queue state and real pipeline modules

## Validation rules

a skill whose code target does not exist is reported MISSING, never ACTIVE; an unimplemented pipeline reports UNIMPLEMENTED

## Failure handling

an absent manifest or unreadable registry degrades to an empty catalog, never a fabricated one

## Known limitations

NOT-YET-EXECUTED: the manifest's benchmarks/skill_eval.py and tests/unit/test_skill_registry.py (Agent 6) do not exist. This is the read-only status projection.

## Success metrics

active/missing skill counts, real run counters

## Fixtures

none yet; tests/unit/test_skill_registry.py is planned

Code target: `app.pipeline_catalog:list_pipelines`.
