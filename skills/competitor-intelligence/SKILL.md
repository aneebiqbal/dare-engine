---
name: Competitor intelligence
version: 1.0.0
summary: Turns stored reference channels into evidence-backed editorial profiles: formats, title and hook patterns, production complexity, confidence and uncertainty.
model: none
---

# Competitor intelligence

`competitor-intelligence` · v1.0.0 · none.

## What it decides

Editorial profiles for each stored reference channel. `api/app/competitor_intel.py:build_profiles` derives formats, title and hook patterns, production complexity, confidence and uncertainty from stored videos and evidence; audience_overlap is always null.

## Inputs

reference rows, stored evidence rows, videos by reference

## Outputs

profiles: creator_name, why_relevant, formats_observed, title_patterns, hook_patterns, production_complexity, evidence_ids, confidence, uncertainty, audience_overlap (null)

## Model routing

none

## Evidence requirements

stored reference_channels/reference_videos and evidence_items; no fabricated CTR, views, retention, revenue or audience overlap

## Validation rules

matched evidence by source_url or normalized title; confidence from supplied fields; uncertainty lists what is not known

## Failure handling

a profile with no matched evidence still reports its confidence and uncertainty, never a guessed metric

## Known limitations

deterministic pattern extraction; production_complexity is inferred from cues, not measured. GET /intel/competitors and the refresh worker are wired separately.

## Success metrics

profiles per channel, confidence distribution, evidence matches

## Fixtures

none yet; tests/unit/test_competitor_intel.py planned

Code target: `app.competitor_intel:build_profiles`.
