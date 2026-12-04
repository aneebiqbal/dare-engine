---
name: Fact-checking
version: 1.0.0
summary: Claim-level review of the whole script: which sentences are claims, their sources and their status.
model: verify_model|script_model (optional, non-overriding)
---

# Fact-checking

`fact-checking` · v1.0.0 · verify_model|script_model (optional, non-overriding).

## What it decides

Which script sentences are factual claims and whether they hold. `api/app/claims.py:review_script` extracts claims, maps plan facts to beats and keeps prior decisions on identical sentences.

## Inputs

script, labelled records, topic_name, concept, plan, previous claims

## Outputs

{claims, excluded, version}

## Model routing

deterministic pass; optional model second opinion on settings.verify_model or settings.script_model

## Evidence requirements

labelled records and the evidence plan's facts

## Validation rules

a deterministic failure is never overridden; identical sentences are reviewed once

## Failure handling

unsupported or disputed claims are flagged and block approval

## Known limitations

sentence-level, token-overlap based; a paraphrased claim can read as partial support.

## Success metrics

claims per script, unresolved rate

## Fixtures

tests/unit/test_claim_eval.py, tests/unit/test_claim_resolution.py

Code target: `app.claims:review_script`.
