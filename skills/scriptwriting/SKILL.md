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

Narration is short spoken lines. One line is at most 22 words. One beat is at most 80 words and at most 4 lines. A single paragraph is not a complete script. Camera, b-roll, editing and sound are production fields, not lines to say. A test that has not been run is labelled PROPOSED_EXPERIMENT. The script says what the creator will do. It does not state a measured result.

## Failure handling

no complete script returns a real error; unsupported claims are flagged, not fatal to saving the idea

## Known limitations

the package's judgement fields may be pending until a small fill call.

## Success metrics

words, flagged claims, plan fallback rate

## Fixtures

tests/unit/test_scripts.py, tests/unit/test_claim_resolution.py,
tests/unit/test_creator_execution.py

### Recording-first writing (Mission 013)

When the persona states recording preferences, `target_seconds` follows
`preferred_video_length`; beginner mode caps the speaking window and asks for one
short line per thought with the visuals carrying the rest. Every spoken line has
deterministic alternatives (`creator_execution.alternatives`): exact, simpler,
talking points, say-it-your-way and no-narration. A proposed experiment is always
written in future tense; the honesty gate is unchanged.

Code target: `app.intelligence:write_script`.
