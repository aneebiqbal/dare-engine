---
name: Creative invention
version: 1.0.0
summary: Generates a cited concept pool with the lab mechanisms, rejects broad and duplicate ideas, critiques and selects 4-5.
model: creative_model|script_model
---

# Creative invention

`creative-invention` · v1.0.0 · creative_model|script_model.

## What it decides

The creative invention lab. `api/app/invention.py:execute_lab_run` generates a 10-16 candidate pool with the mechanism brief, rejects broad and duplicate concepts, applies the critic, scores and selects.

## Inputs

run_id, topic_id, user, optional job_id, mode

## Outputs

lab_run status plus persisted concepts and rejections with reasons

## Model routing

settings.creative_model or settings.script_model for the pool; creative.critique for the critic pass

## Evidence requirements

stored evidence for the topic, prior lab concepts and creator context

## Validation rules

reject_broad, dedupe_pool, apply_critic, score_concept, select_concepts

## Failure handling

a fallback or empty pool fails the run with the real reason; never padded

## Known limitations

selection is deterministic scoring; the critic is one bounded model pass. The lab is a separate queue kind (lab_invent.v1), not a research run.

## Success metrics

pool size, rejected broad/duplicate/critic, selected count

## Fixtures

tests/unit/test_invention.py

Code target: `app.invention:execute_lab_run`.
