---
name: Opportunity discovery
version: 1.0.0
summary: Assesses proposed opportunity cards against evidence and selects a mixed slate.
model: none
---

# Opportunity discovery

`opportunity-discovery` · v1.0.0 · none.

## What it decides

Which opportunity cards are real, filmable and worth a slate. `api/app/opportunities.py:assess` scores each card; select() then picks a mixed set. A card starts from an audience frustration when the pack has one. A technical comparison is not the default premise.

## Inputs

raw cards, evidence pack, creator, prior cards

## Outputs

per-card verdict, gates, fixes, scores, effort, lenses, new_direction, closest

## Model routing

none

## Evidence requirements

pack evidence records, demand signals and the creator profile

## Validation rules

hard gates, evidence refs, video-only-evidence rule, triage, new-direction check,
tech-entertainment format downrank (`playbook.entertainment_format_penalty`)

## Failure handling

a card with missing fields is REJECT with codes, never padded

## Known limitations

scores are labelled heuristics; the slate is not a forecast of performance.

## Success metrics

accept rate, mix coverage, duplicate family rate

## Fixtures

tests/unit/test_hidden_opportunities.py, tests/unit/test_playbook_opportunities.py

Code target: `app.opportunities:assess`.
