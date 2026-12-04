---
name: Humor development
version: 1.0.0
summary: Requires a humor mechanism with comic logic, scores that signal in the lab, and still records a 'funnier' feedback click.
model: none
---

# Humor development

`humor-development` · v1.0.0 · none.

## What it decides

Two checks. `api/app/creative.py:humor_is_meaningful` accepts a humor line only when it names comic logic (a misunderstanding, a reversal, a tool that judges or refuses). A stub such as "random jokes" is `EMPTY_HUMOR`. The lab gate `invention.reject_broad` requires that line on every candidate. `invention.score_concept` still reports `humor_potential` from the line, the twist, and the mechanism. Separately, `api/app/assistant.py:_parse_intent` maps 'funnier / funny / more humor' to the feedback code 'funnier' and records a creative_signals row.

## Inputs

assistant message text

## Outputs

(intent, detail); intent 'feedback' with code 'funnier'

## Model routing

none (regex parse)

## Evidence requirements

the message text only; no analytics

## Validation rules

only known feedback codes are accepted

## Failure handling

an unknown code is refused, never silently recorded

## Known limitations

The feedback click is still only a stored signal. personalization.REASONS does not include a humor code, so that click is not a ranking adjustment. Generation does not invent jokes. It rejects a humor field that has no mechanism.

## Success metrics

humor feedback signals recorded; empty humor rejected; lab humor_potential scored 0-4

## Fixtures

tests/unit/test_personalization.py

Code target: `app.creative:humor_is_meaningful` and `app.assistant:_parse_intent`.
