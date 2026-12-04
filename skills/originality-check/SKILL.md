---
name: Originality check
version: 1.0.0
summary: Scores originality 0-4 against the channel's existing titles and flags near-duplicate premises.
model: none
---

# Originality check

`originality-check` · v1.0.0 · none.

## What it decides

How original a concept is for this channel. `api/app/qualification.py:_distinctiveness` compares title/angle tokens with existing titles; creative.concept_similarity adds premise, demonstration, promise and payoff overlap.

## Inputs

candidate, existing titles or idea dicts

## Outputs

0-4 integer; near_duplicates with similarity, basis and shared terms

## Model routing

none

## Evidence requirements

stored idea titles and concept fields

## Validation rules

token-set overlap thresholds; a near-duplicate premise becomes a gate

## Failure handling

no existing titles means the evidence flag is false, not a guessed 4

## Known limitations

embedding-free token overlap; a synonym rewording can slip through.

## Success metrics

distinctiveness distribution, near-duplicate recall

## Fixtures

tests/unit/test_creative_quality.py, tests/unit/test_daily_discovery_originality.py

Code target: `app.qualification:_distinctiveness`.
