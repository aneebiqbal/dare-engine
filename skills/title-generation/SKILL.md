---
name: Title generation
version: 1.0.0
summary: Deterministically repairs a title that reports an unrun experiment as done; primary titles come from the ideation model call.
model: none
---

# Title generation

`title-generation` · v1.0.0 · none.

## What it decides

A safer rewrite of a title that claims an unrun result. `api/app/creative.py:proposal_title` drops the invented outcome clause, restores gerund form and corrects a misread version.

## Inputs

candidate, records

## Outputs

a suggested title, or None when nothing useful would change

## Model routing

none

## Evidence requirements

evidence numbers and versions; the concept's experiment_status

## Validation rules

outcome clauses are removed, not softened; the rewrite is a hint, never applied silently

## Failure handling

returns None when the result would be unchanged, too short or too close to the original

## Known limitations

a repair, not a generator. Primary titles are produced by the ideation model call and by scripts.deterministic_package's provisional titles.

## Success metrics

rewrite rate, human acceptance

## Fixtures

tests/unit/test_creative_quality.py

Code target: `app.creative:proposal_title`.
