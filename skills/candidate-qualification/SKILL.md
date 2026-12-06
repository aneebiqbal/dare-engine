---
name: candidate-qualification
description: The ideation tournament: bounded model rounds that propose concepts, then deterministic quality, coverage, duplicate and editorial gates. Returns only qualified (or honestly rescued) concepts.
---

# Candidate-qualification skill

`candidate-qualification` · v1 · one model call per ideation round + deterministic gates.

**This formalizes an existing tournament, it does not build a new one.**
`intelligence.ideate()` already runs up to `MAX_IDEATION_ROUNDS` (3) rounds,
each asking the model for a batch of candidate concepts
(`generate_with_user`, one call per round, not per candidate), then applying
every gate below before a single candidate reaches the script-writing stage.
`curiosity-check` (see its own `SKILL.md`) now runs between this skill's
model call and its deterministic gates.

| Field | Value |
| --- | --- |
| Code | `api/app/intelligence.py:ideate()`, `generate_with_user()`, `assess_candidates()`, `split_qualified()`, `dedupe_concepts()`, `drop_covered()`, `explain_quality()` |
| Input | evidence records, prior channel titles/rejections, creator feedback (`build_steer`), creator preferences |
| Output | `{candidates, rejected, stats: {generated, rounds, rejected_generic, rejected_duplicate, rejected_already_covered, rejected_gates}, fallback}` |
| Model requirement | `settings.creative_model or settings.script_model` — routable to a sharper, slower specialist without touching every other stage |
| Target pool | `TARGET_CANDIDATES` qualified concepts; stops early once `MIN_QUALIFIED` is reached, so a strong first round does not force a second one just to pad the count |
| Deterministic checks | near-duplicate title/angle (Jaccard overlap, `concept_similarity`), already-covered vs. the channel's own history (`drop_covered`), generic/vague title and promise (`explain_quality`'s `TITLE_CHECK` bar), unsupported citation (no evidence id) |
| Failure behavior | a round that returns zero qualified candidates is reported in `stats`, not padded with a fabricated one; `ideate` can legitimately return fewer than `TARGET_CANDIDATES`, including zero |
| Fixtures | `tests/unit/test_intelligence.py`, `tests/unit/test_intelligence_research.py` (existing, not new to this change) |

Related, separately-scored originality signal (not this skill, but feeding
the same decision): `api/app/qualification.py:_distinctiveness()` scores
0–4 against the channel's last 100 idea titles, folded into the editorial
score; `api/app/creative.py:diversity()` checks structural diversity across
a shortlist (title + "demonstration" overlap).

Not yet built: semantic/embedding-based duplicate detection — every check
above is token-set Jaccard overlap on title/angle text, not meaning. A title
reworded with synonyms can still slip through; this is the known limitation
"research more" is most likely to hit.

## Executable skill (round 4)

This skill is registered in `app.skills` and executes through
`app.skills.run("candidate-qualification", inputs, ctx)` — input/output JSON-schema validation,
declared budget and tools, and one `skill_executions` row per call (version,
outcome, duration, model, usage). Manifest: [`skill.json`](skill.json)
(implementation pointer `app.skills.builtin:candidate_qualification`). Benchmark: none offline — needs a model: no offline benchmark; covered by unit tests with stubbed model output.
Statistics: `GET /skills` and the Pipeline Center.
