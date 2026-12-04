---
name: Candidate qualification
version: 1.0.0
summary: Which video concepts survive the ideation tournament
model: CREATIVE_INFERENCE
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
| Target pool | `TARGET_CANDIDATES` (4) qualified concepts in one reply; `developed_limit` keeps a fifth when the clock covers another develop call and a script. A strong first round does not force a second one just to pad the count |
| Deterministic checks | near-duplicate title/angle (`concept_similarity` + semantic blob match in `api/app/semantic.py`), channel ideas and recent lab concepts (`enrich_qualification_prior`), creative-memory rejection patterns, hard gates `no_evidenced_demand` and `weak_differentiation`, Breakthrough-style `generic_entertainment_packaging`, already-covered (`drop_covered`), generic packaging (`explain_quality`), unsupported citation |
| Failure behavior | a round that returns zero qualified candidates is reported in `stats`, not padded with a fabricated one; `ideate` can legitimately return fewer than `TARGET_CANDIDATES`, including zero |
| Fixtures | `tests/unit/test_intelligence.py`, `tests/unit/test_intelligence_research.py` (existing, not new to this change) |

Related, separately-scored originality signal (not this skill, but feeding
the same decision): `api/app/qualification.py:_distinctiveness()` scores
0–4 against the channel's last 100 idea titles, folded into the editorial
score; `api/app/creative.py:diversity()` checks structural diversity across
a shortlist (title + "demonstration" overlap).

Semantic near-duplicate: full-concept blob comparison in `semantic.near_duplicate_score`
(token Jaccard always; local embeddings when Ollama is reachable). Shared
cited URLs tighten the threshold. Embedding path is optional; hermetic tests
use tokens only.
