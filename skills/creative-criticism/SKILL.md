---
name: Creative criticism
version: 1.0.0
summary: One bounded model critique pass plus a deterministic defect, lens and score read of each candidate.
model: creative_model|script_model
---

# Creative criticism

`creative-criticism` · v1.0.0 · creative_model|script_model.

## What it decides

What is wrong with a candidate. `api/app/creative.py:critique` returns model criticisms. The deterministic `assess()` and `entertainment_findings()` return defects, including technical explainers, boring product summaries, article recommendations, predictable "I try X" packaging, and empty humor. They also return opportunity lenses, near-duplicates, and five scores.

## Inputs

user, candidates, records, creator

## Outputs

(criticisms, fallback); assess() returns defects, defect_codes, lenses, near_duplicates, scores

## Model routing

settings.creative_model or settings.script_model; the deterministic read makes no call

## Evidence requirements

evidence titles, creator niche and expertise

## Validation rules

defect codes must be in DEFECTS; index bounds checked; model defects merged with deterministic ones

## Failure handling

a model fallback returns empty criticisms and fallback=True, never a fabricated verdict

## Known limitations

the critique is advisory; deterministic gates decide rejection.

## Success metrics

defect rate, critique fallback rate

## Fixtures

tests/unit/test_creative.py, tests/unit/test_creative_quality.py

Code target: `app.creative:critique`.
