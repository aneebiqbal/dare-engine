---
name: Production planning
version: 1.0.0
summary: The production board: cards, lanes, scene progress, checklist and move rules.
model: none
---

# Production planning

`production-planning` · v1.0.0 · none.

## What it decides

What work is in flight and what move is allowed. `api/app/production.py:build_board` assembles cards and lanes; move_check and bulk_check enforce the lane rules.

## Inputs

user

## Outputs

board with cards, lanes, scene progress and move validation

## Model routing

none

## Evidence requirements

stored idea status, current script version, claims and publications

## Validation rules

move_check/bulk_check enforce lane transitions; integrity() reports script/claim freshness

## Failure handling

an illegal move returns a reason, never a silent state change

## Known limitations

a board projection, not a scheduler; it does not assign people or dates beyond the stored fields.

## Success metrics

cycle time per card, blocked moves

## Fixtures

tests/unit/test_production_board.py, tests/unit/test_production_flow.py

Code target: `app.production:build_board`.
