---
name: Preference learning
version: 1.0.0
summary: Bounded creator preference learning from explicit feedback; a small ranking tie-breaker, never an editorial override.
model: none
---

# Preference learning

`preference-learning` · v1.0.0 · none.

## What it decides

How one explicit rejection nudges future ranking. `api/app/personalization.py:apply_feedback` adjusts the dimensions the reason speaks to, clamped per dimension.

## Inputs

prefs, reason, note

## Outputs

prefs with clamped adjustments, capped history, reason_counts and learning_enabled

## Model routing

none

## Evidence requirements

explicit rejection reasons only

## Validation rules

REASON_DELTAS clamped to +/-1.0, history capped at 20, ranking boost bounded to +/-5

## Failure handling

an unknown reason raises ValueError; learning can be disabled and preferences reset

## Known limitations

a tie-breaker only; it never changes the canonical editorial score or invents evidence. Strategy-evolution proposals are not implemented.

## Success metrics

adjustment distribution, boost effect on ranking

## Fixtures

tests/unit/test_personalization.py

Code target: `app.personalization:apply_feedback`.
