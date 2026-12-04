---
name: Humor development
version: 1.0.0
summary: Recognises humor-related feedback ('funnier') and records it as a creative signal. No humor generation or scoring exists yet.
model: none
---

# Humor development

`humor-development` · v1.0.0 · none.

## What it decides

Whether a message is humor feedback. `api/app/assistant.py:_parse_intent` maps 'funnier / funny / more humor' to the feedback code 'funnier'; the assistant records it as a creative_signals row.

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

NOT-YET-EXECUTED: no humor generation, humor rubric or humor score exists. The code only recognises the request and stores a signal; personalization.REASONS does not yet include a humor code, so the signal is not a ranking adjustment.

## Success metrics

humor feedback signals recorded; humor quality not yet measured

## Fixtures

tests/unit/test_personalization.py

Code target: `app.assistant:_parse_intent`.
