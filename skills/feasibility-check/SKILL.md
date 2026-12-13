---
name: Feasibility check
version: 1.1.0
summary: Estimates production difficulty and recording effort for THIS creator, chooses the A–H filmmaking format, and classifies how two ideas relate.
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

## Creator execution gate (Mission 013)

`api/app/creator_execution.py:filmability` answers the owner's real question: can
this creator start recording **today**, at a desk, with what they have? It adds
hard gates the archetype estimate does not know: an explicit gear requirement,
a heavy technical explanation, a generic packaging premise, or no demonstration
at all. A hard gate moves the idea to `future_project` and it is never offered as
the best thing to record today. Output: score 0–100, verdict, format, prep/record/edit
minutes, face-camera need, first action and camera-optional approaches A–D.

## Creative format intelligence (Mission 015)

`creator_execution.FORMATS` is the A–H filmmaking format library: make_reveal,
try_react, visual_explanation, challenge, comparison, transformation,
mini_story, interactive_invention. `choose_format` picks from the mechanism the
concept names, else from the premise/demonstration/visible-result vocabulary,
defaulting to visual_explanation. The format is chosen before narration is
written, so the script serves the way the idea is shown. Legacy ids
(`show_and_tell`, `challenge_reaction`) still resolve to a label.

`classify_similarity` distinguishes a near-duplicate from a variant, a repeated
subject, a new application and a new mechanism, so the shelf can group honestly
instead of calling every overlap the same joke.

## Success metrics

effort distribution, needs list; film-today rate on the daily pick; duplicate
groups by relationship

## Fixtures

tests/unit/test_playbook_opportunities.py, tests/unit/test_production_flow.py,
tests/unit/test_creator_execution.py

Code target: `app.playbook:estimate_effort`.