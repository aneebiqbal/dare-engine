---
name: Trend discovery
version: 1.0.0
summary: Fetches and ranks current topics from the fallback chain under one deadline, relevant to the channel.
model: none
---

# Trend discovery

`trend-discovery` · v1.0.0 · none.

## What it decides

What is currently rising for the channel's seeds. `api/app/trending.py:trending_for` walks the fallback chain and ranks by relevance to the brief.

## Inputs

seeds (niche/interest terms), existing titles, limit, optional context and user_id

## Outputs

{items, chain:[{source, outcome, detail}], fetched_at, status}

## Model routing

none

## Evidence requirements

live provider results; a cached window younger than CACHE_SECONDS is reused

## Validation rules

relevance ranking against seed terms; existing topics excluded

## Failure handling

every chain step reports its outcome; a refused quota is stated, not imitated

## Known limitations

ranking is a labelled heuristic; no fabricated view or growth numbers.

## Success metrics

ranked topics per seed, chain fallbacks used

## Fixtures

tests/unit/test_trending_relevance.py, tests/unit/test_trend_radar.py

Code target: `app.trending:trending_for`.
