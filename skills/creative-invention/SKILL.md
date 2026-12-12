---
name: Creative invention
version: 1.0.0
summary: Generates a cited concept pool from the editable creative DNA and lab mechanisms, rejects tutorials and flat jokes, critiques and selects 4-5.
model: creative_model|script_model
---

# Creative invention

`creative-invention` · v1.0.0 · creative_model|script_model.

## What it decides

The creative invention lab. `api/app/invention.py:execute_lab_run` reads `playbook.creative_dna` and `playbook.CREATIVE_MECHANISMS`. A deep run asks for 10-16 premises. Quick and daily stay smaller because a 16-candidate reply measured about 8 minutes and missed a 300s budget. The run rejects broad, tutorial, technical-explainer, and empty-humor concepts, applies the critic, scores, and selects 4 on a quick run or 5 otherwise.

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

### Assisted preparation handoff (Mission 014)

A selected lab concept is a subject, not a build. The lab hands it to
`invention-preparation` (`api/app/invention_package.py`), which produces the
minimum viable invention, its exact functionality, a simple visual design, the
tools, a ready-to-paste coding-agent prompt, demonstration steps, recording
opportunities and a test procedure — and, for mechanisms with a real widget, a
working self-contained demo. The workflow is demonstration-first:
invent → prepare → try → capture → observe → narrate → edit → finish. A script
is never a prerequisite for starting.
