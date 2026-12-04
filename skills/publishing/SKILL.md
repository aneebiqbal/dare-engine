---
name: Publishing
version: 1.0.0
summary: Assembles the publishing package (title, description, thumbnail, captions, platform checklist) from persisted records.
model: none
---

# Publishing

`publishing` · v1.0.0 · none.

## What it decides

Whether an idea is ready to publish and with what metadata. `api/app/publishing.py:build` assembles the package from the current script version and the dossier.

## Inputs

idea, records, channel

## Outputs

package with format requirements, disclosure checklist, publication checklist, fact_status and a ready flag

## Model routing

none

## Evidence requirements

current script version, dossier, claim status and platform requirements

## Validation rules

ready only when the idea is approved, has no unresolved claims and no pending outcome

## Failure handling

never claims a publication without a recorded manual publication

## Known limitations

a preparation surface, not an auto-publisher.

## Success metrics

ready rate, unresolved claims at publish

## Fixtures

tests/unit/test_pdf_dossier.py, tests/unit/test_production_flow.py

Code target: `app.publishing:build`.
