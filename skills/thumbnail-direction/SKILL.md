---
name: Thumbnail direction
version: 1.0.0
summary: Reads saved thumbnail directions (concept, composition, focal point, contrast, on-screen text) for the dossier.
model: none
---

# Thumbnail direction

`thumbnail-direction` · v1.0.0 · none.

## What it decides

Which thumbnail directions an idea carries. `api/app/dossier.py:_thumbnails` reads script.thumbnail_concepts and falls back to a plain thumbnail_concept.

## Inputs

idea, script

## Outputs

list of rows: title, concept, composition, focal_point, contrast, text

## Model routing

none

## Evidence requirements

saved thumbnail directions on the current script version

## Validation rules

a row is kept only if it carries a concept, composition, focal point, contrast or text

## Failure handling

no saved direction returns an empty list, never a stock thumbnail

## Known limitations

reads what was saved; it does not generate a new thumbnail concept.

## Success metrics

thumbnail rows per idea

## Fixtures

tests/unit/test_pdf_dossier.py

Code target: `app.dossier:_thumbnails`.
