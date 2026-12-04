---
name: Audience discovery
version: 1.0.0
summary: Collects audience questions and problems for a topic from every permitted lane and classifies demand signals.
model: none
---

# Audience discovery

`audience-discovery` · v1.0.0 · none.

## What it decides

Which audience questions and problems exist for a topic. `api/app/demand.py:discover` runs the lanes side by side and classifies each signal as OBSERVED_DEMAND or INDIRECT_DEMAND_SIGNAL. Those problems are creative fuel for ideation. A video title is coverage of what already exists, not the idea.

## Inputs

topic, optional already-retrieved records, timeout, budget_seconds, allow_youtube

## Outputs

{signals, sources:[{source, label, outcome, found, detail}]}

## Model routing

none

## Evidence requirements

retrieved titles, YouTube comments, Reddit, Quora-indexed questions, GitHub issues for software topics

## Validation rules

question extraction and demand classification; lanes without credentials are skipped with the reason

## Failure handling

a lane that times out or errors is reported with its outcome; healthy lanes still return

## Known limitations

Quora has no official API (Brave-indexed only); Hacker News is never asked; YouTube comment lane needs a retrieved video and a key.

## Success metrics

signals found per lane, observed-demand count

## Fixtures

tests/unit/test_research.py, tests/unit/test_intelligence.py

Code target: `app.demand:discover`.
