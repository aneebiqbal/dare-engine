---
name: Research planning
version: 1.0.0
summary: Deterministic source routing for one topic: which providers to query, which to skip and why.
model: none
---

# Research planning

`research-planning` · v1.0.0 · none.

## What it decides

Which evidence sources a run may use. `api/app/intelligence.py:source_plan` plans only sources that work and lists the rest under skipped with an honest reason.

## Inputs

topic, optional persona, optional reference channels

## Outputs

{sources, skipped, categories, feeds, reference_feeds, socialcrawl_platforms}

## Model routing

none

## Evidence requirements

provider credentials, quota state and curated feed categories

## Validation rules

a provider with no connector or credentials is skipped, never imitated; a quota-spent provider is skipped until reset

## Failure handling

a slow credential/settings read degrades to not-configured and is not cached when transient

## Known limitations

source selection is deterministic; it does not judge source quality beyond the authority class.

## Success metrics

planned vs skipped sources, quota blocks

## Fixtures

tests/unit/test_intelligence.py, tests/unit/test_research_providers_discovery.py

Code target: `app.intelligence:source_plan`.
