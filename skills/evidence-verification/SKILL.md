---
name: Evidence verification
version: 1.0.0
summary: Deterministic per-claim check that a cited evidence id actually supports the claim text.
model: none (optional non-overriding model second opinion)
---

# Evidence verification

`evidence-verification` · v1.0.0 · none (optional non-overriding model second opinion).

## What it decides

Whether a factual claim is supported by the evidence it cites. `api/app/scripts.py:validate_claims` checks the citation text, not the mere existence of the id.

## Inputs

claims [{text, source_ids}], labelled records

## Outputs

claims annotated with status, reason, evidence_overlap, source_authority, validator, validated_at

## Model routing

none for the deterministic pass; settings.verify_model or settings.script_model for the optional second opinion

## Evidence requirements

labelled evidence records and the retrieved citation text

## Validation rules

empty text, first-person assertion, missing citation, number/year/entity mismatch and negation checks; token-overlap threshold

## Failure handling

an unsupported claim is UNSUPPORTED, never dropped silently; a deterministic failure is never upgraded by the model

## Known limitations

token overlap, not semantic entailment; a paraphrase can read as partial support.

## Success metrics

SUPPORTED / PARTIALLY_SUPPORTED / DISPUTED / UNSUPPORTED distribution

## Fixtures

tests/unit/test_claim_eval.py, tests/unit/test_claim_resolution.py

Code target: `app.scripts:validate_claims`.
