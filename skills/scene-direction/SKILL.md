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

Each scene has a purpose, a duration, the words to say, what to show, the action, camera and on-screen text, B-roll, an editing note, a sound or humor cue, and a transition. The words to say are the narration. The other fields are recording directions. The order adapts to the number of scenes. It runs curiosity, setup, discovery, escalation, then humor only when a beat is spare, then twist and payoff. A proposed test carries the label PROPOSED_EXPERIMENT.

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

Spoken narration is not copied into the camera, b-roll, editing or sound fields. A beat whose narration is one long paragraph fails the script length check.

## Failure handling

missing beats or unresolved claims appear as gates, not silent omissions

## Known limitations

a plan, not a shot list generator; it reads what the script already says.

## Success metrics

planned seconds, open gates

## Fixtures

tests/unit/test_production_board.py, tests/unit/test_production_flow.py,
tests/unit/test_creator_execution.py

### Scene execution (Mission 013)

The coach shows one shot at a time: the current line (with alternatives), what
should appear on screen, what to do, estimated duration and what counts as
complete. Practice mode has no record button; marking a shot persists through the
same checklist the teleprompter writes, so a refresh resumes on the same shot.

Code target: `app.production:recording_plan`.
