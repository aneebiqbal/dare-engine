---
name: originality-check
description: Premise-level near-duplicate check of concepts against the channel's own ideas (including rejected and archived ones) and within the batch.
---

# Originality-check skill

`originality-check` · v1.0.0 · deterministic, no model call.

| Field | Value |
| --- | --- |
| Code | `api/app/skills/builtin.py:originality_check` → `creative.near_duplicates` (concept-field overlap when both sides carry a premise/demonstration, title/premise overlap otherwise) and `intelligence.concept_similarity` within the batch |
| Input | `{"candidates": [...], "prior": [ideas or titles], "topic": str?}` |
| Output | `{"results": [{title, duplicate, similar_to: [{title, similarity, basis, status}], repeats_in_batch}], "threshold"}` |
| Tunable (bounded) | `threshold` 0.40–0.85 (default 0.6 = `creative.NEAR_DUPLICATE_THRESHOLD`, which uses the concept scorer's own `same_direction` rule) |
| Call site | read-only annotation on the concepts a research run keeps; ideation's own `dedupe_concepts` still decides what is dropped |
| Benchmark | `eval/cases.jsonl` (3 train / 2 eval) |

Known limitation: token and field overlap, not meaning. A reworded premise
with synonyms can slip through; there is no embedding model in this path.
