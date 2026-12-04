---
name: Creator intelligence
version: 1.0.0
summary: Runs the bounded research pipeline end to end: plan, retrieve, demand, cluster, gap, qualify, ideate, angle, gate, script, validate, save.
model: creative_model|script_model|verify_model
---

# Creator intelligence

`creator-intelligence` · v1.0.0 · creative_model|script_model|verify_model.

## What it decides

One bounded, checkpointed research run for a topic. `api/app/intelligence.py:execute_topic_run` moves through STAGES and persists every finished stage, so an interrupted run resumes instead of re-running.

## Inputs

run_id, topic_id, user, resume flag, optional job_id, mode

## Outputs

research_run row plus evidence, ideas, scripts, counters and per-stage progress events

## Model routing

creative work on settings.creative_model or settings.script_model; claim second opinion on settings.verify_model or settings.script_model

## Evidence requirements

stored evidence_items for the topic; every saved idea cites evidence ids

## Validation rules

qualification.hard_gates, claim review, dedupe/coverage gates, rescue blockers

## Failure handling

a stage past the ceiling is not started; the run stops at its last checkpoint with the real reason, and interrupted/cancelled runs are never silently re-executed

## Known limitations

no semantic/embedding duplicate detection; token-set Jaccard only. Deep research is a separate deepen path.

## Success metrics

time-to-first-evidence, time-to-first-idea, time-to-script, failure rate, duplicate premise rate

## Fixtures

tests/unit/test_intelligence.py, tests/unit/test_intelligence_research.py

Code target: `app.intelligence:execute_topic_run`.
