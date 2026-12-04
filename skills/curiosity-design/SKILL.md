---
name: Curiosity design
version: 1.0.0
summary: Scores curiosity 0-4 from premise tension, open-question lenses, title specificity and an explicit unknown. The reject filter is curiosity-check.
model: none
---

# Curiosity design

`curiosity-design` · v1.0.0 · none.

## What it decides

How curious a concept is. `api/app/creative.py:quality_scores` returns scores.curiosity with the reasons and evidence ids that moved it.

## Inputs

candidate, records, creator, prior, lenses, findings

## Outputs

scores.curiosity {score, reasons, evidence_ids}

## Model routing

none

## Evidence requirements

opportunity lenses and their evidence ids; title and premise text

## Validation rules

a question mark or punctuation alone never scores; a stated result or packaging lowers the score

## Failure handling

no curiosity score is invented; a missing lens lowers it with a stated reason

## Known limitations

an assessment, not a generator. The separate reject filter lives in curiosity-check (intelligence.py:curiosity_gate).

## Success metrics

curiosity score distribution, correlation with selection

## Fixtures

tests/unit/test_creative_quality.py, tests/unit/test_agent_control.py

Code target: `app.creative:quality_scores`.
