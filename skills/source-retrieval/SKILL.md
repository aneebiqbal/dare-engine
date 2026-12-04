---
name: Source retrieval
version: 1.0.0
summary: Fetches, validates, deduplicates and ranks evidence under a hard deadline, lane by lane.
model: none
---

# Source retrieval

`source-retrieval` · v1.0.0 · none.

## What it decides

Which evidence records enter a run and in what order. `api/app/intelligence.py:collect_evidence` gives each provider its own lane, dedupes by fingerprint and ranks with rank_evidence.

## Inputs

topic, plan, optional deadline, optional user_id

## Outputs

(records, counters); each record stamped with authority and relevance

## Model routing

none

## Evidence requirements

provider responses; fingerprints dedupe; rank_evidence orders the pack the model reads

## Validation rules

circuit/quota checks before any request; topic relevance filter; sufficiency counters

## Failure handling

a source that misses the deadline is a reported failure; the healthy sources are still returned

## Known limitations

the model reads only the head of the ranked list; a slow provider cannot block a fast one but can still miss the deadline.

## Success metrics

records per provider, failures, deadline misses

## Fixtures

tests/unit/test_intelligence_research.py, tests/unit/test_web_research.py

Code target: `app.intelligence:collect_evidence`.
