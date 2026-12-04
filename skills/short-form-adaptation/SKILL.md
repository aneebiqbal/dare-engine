---
name: Short-form adaptation
version: 1.0.0
summary: Cuts a Short from consecutive sentences of one beat; nothing is invented at export time.
model: none
---

# Short-form adaptation

`short-form-adaptation` · v1.0.0 · none.

## What it decides

Whether a beat yields a self-contained Short. `api/app/scripts.py:_short_from` takes consecutive sentences within the word bounds and labels the source script_excerpt.

## Inputs

beat (narration, point, beat name)

## Outputs

{title, hook, from_beat, script, source: script_excerpt}

## Model routing

none

## Evidence requirements

the saved beat narration

## Validation rules

SHORT_MIN_WORDS and SHORT_MAX_WORDS bounds; the cut must be consecutive sentences

## Failure handling

a beat that cannot yield a Short returns None, never padded

## Known limitations

an excerpt, not a re-write; dossier._shorts prints exactly what was saved.

## Success metrics

shorts per script, word bounds

## Fixtures

tests/unit/test_scripts.py, tests/unit/test_pdf_dossier.py

Code target: `app.scripts:_short_from`.
