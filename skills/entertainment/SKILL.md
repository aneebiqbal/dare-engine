---
name: Entertainment
version: 1.0.0
summary: Scores an idea for watchability — immediate visual interest, curiosity, surprise, payoff and feasibility — and blocks the packaging that reads as generic tech media.
model: none
---

# Entertainment

`entertainment` · v1.0.0 · none.

## What it decides

Whether an idea is worth watching, separately from whether it is well evidenced.
An abstract technical idea with excellent research must not be recommended
solely because its evidence is strong: the strongest recommendation is
something worth watching that this creator can actually make.

## Where the rules live

- `api/app/creative.py:entertainment_findings` — deterministic findings with
  block codes `TECHNICAL_EXPLANATION`, `BORING_SUMMARY`,
  `ARTICLE_RECOMMENDATION`, `PREDICTABLE_TRY`, `EMPTY_HUMOR`; `ENTERTAINMENT_BLOCKS`
  adds `GENERIC_TUTORIAL`.
- `api/app/creative.py:quality_scores` — 0–4 `curiosity`, `payoff`,
  `reach_potential`, `feasibility`, `originality`, `audience_relevance`, each
  with reasons.
- `api/app/playbook.py:entertainment_format_penalty` — subtracts 2–4 points from
  an opportunity slate for generic technology packaging; see
  `PREFERRED_ENTERTAINMENT_ARCHETYPES` and `GENERIC_ENTERTAINMENT_DEFECTS`.
- `api/app/invention.py:score_concept` — ten criteria 0–4 including
  `audience_appeal`, `humor_potential`, `curiosity`, `visual_potential`,
  `payoff` and `ease_of_production`.

## Inputs

candidate concept, title, angle, stored evidence, creator preferences

## Outputs

findings with codes and reasons; 0–4 sub-scores; a blocked flag

## Model routing

none (deterministic). The creative model may propose humor mechanics, but the
block decisions are code.

## Evidence requirements

the concept text; no view, retention or revenue number is ever invented

## Validation rules

a block code must name the defect; a strong evidence score never overrides a
block

## Failure handling

no concept gives no findings, never a fabricated positive

## Known limitations

a labelled heuristic over text; it cannot see the finished video.

## Success metrics

block rate by code; watchability score distribution; whether the daily pick
scores above the shelf median

## Fixtures

tests/unit/test_creative_quality.py, tests/unit/test_invention.py

Code target: `app.creative:entertainment_findings`.
