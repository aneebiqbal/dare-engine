---
name: Storytelling
version: 1.0.0
summary: Assembles the full story treatment: 3 title/thumbnail options, humor and twist beats, a scene plan and a production block.
model: creative_model|script_model
---

# Storytelling

`storytelling` · v1.0.0 · creative_model|script_model.

## What it decides

The story treatment for an idea. `api/app/storytelling.py:generate_treatment` calls the model and assemble_treatment normalizes and validates the contract; a failure falls back to derived_treatment and says so.

## Inputs

user, idea, records, creator

## Outputs

(treatment, meta); treatment has creative_direction, premise, viewer_promise, 3 title_options, humor_beats, twist_beat, scenes, shorts, production

## Model routing

settings.creative_model or settings.script_model

## Evidence requirements

stored evidence and the idea's validated facts; result dependence is flagged per scene

## Validation rules

at least 4 scenes, exactly 3 title/thumbnail options, jsonschema contract, invented-result flags

Narration is spoken lines, shaped so a paragraph cannot be stored as one block. Production fields (show, camera, b-roll, editing, sound, transition) stay off the spoken line. A proposed test is labelled PROPOSED_EXPERIMENT and does not state a result. Scene order adapts. Curiosity, setup, discovery, escalation, humor, twist and payoff are used only as far as the idea supports them.

## Failure handling

a model failure or contract mismatch returns derived_treatment with fallback=True and the real model_error

## Known limitations

the treatment is the story artifact. The production book PDF is api/app/production_book.py and prints narration before recording directions.

## Success metrics

fallback rate, scenes per treatment, invented-result flags

## Fixtures

none yet; tests/unit/test_storytelling.py planned

Code target: `app.storytelling:generate_treatment`.
