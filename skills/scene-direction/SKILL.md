---
name: Scene direction
version: 1.0.0
summary: Builds the scene-by-scene recording plan: purpose, narration, visual, duration, shots, B-roll and prep.
model: none
---

# Scene direction

`scene-direction` · v1.0.0 · none.

## What it decides

How to record an idea scene by scene. `api/app/production.py:recording_plan` turns the current script into scenes, shots, B-roll, demo and prep items with stable keys.

## Inputs

idea (current script version)

## Outputs

scenes, shots, broll, demo, prep, setup, gates, integrity, planned_seconds

## Model routing

none

## Evidence requirements

the current script version and its claims

## Validation rules

script, claims, approval and recording gates; shots matched back to beats

## Failure handling

missing beats or unresolved claims appear as gates, not silent omissions

## Known limitations

a plan, not a shot list generator; it reads what the script already says.

## Success metrics

planned seconds, open gates

## Fixtures

tests/unit/test_production_board.py, tests/unit/test_production_flow.py

Code target: `app.production:recording_plan`.
