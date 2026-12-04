---
name: Twist design
version: 1.0.0
summary: Recognises 'twist / unexpected' feedback and records a creative signal. No twist generation or scoring exists yet.
model: none
---

# Twist design

`twist-design` · v1.0.0 · none.

## What it decides

Whether a message asks for a twist. `api/app/assistant.py:_parse_intent` maps 'more surprising / twist / unexpected' to the feedback code 'more_surprising'; the assistant records it as a creative_signals row.

## Inputs

assistant message text

## Outputs

(intent, detail); intent 'feedback' with code 'more_surprising'

## Model routing

none (regex parse)

## Evidence requirements

the message text only

## Validation rules

only known feedback codes are accepted

## Failure handling

an unknown code is refused, never silently recorded

## Known limitations

NOT-YET-EXECUTED: no twist generation, twist rubric or twist score exists. The code only recognises the request and stores a signal.

## Success metrics

twist feedback signals recorded; twist quality not yet measured

## Fixtures

tests/unit/test_personalization.py

Code target: `app.assistant:_parse_intent`.
