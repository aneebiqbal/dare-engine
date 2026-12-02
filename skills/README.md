# Skills

Editable, versioned tuning surfaces for one pipeline capability each — a
rubric/prompt file plus, where there's a real check to make, a small
deterministic function in the code it tunes. Not a second execution
framework: every skill here is read by the existing pipeline
(`api/app/intelligence.py`'s research run, or the clip-scoring moment
picker), never by a separate runner.

| Skill | What it decides | Model call? |
| --- | --- | --- |
| `clip-scoring/` | Which moments in a transcript become clips | yes, per candidate + a rerank pass |
| `candidate-qualification/` | Which video concepts survive the ideation tournament | yes, per round (shared with ideation's own model call) |
| `curiosity-check/` | Rejects curiosity manufactured by phrasing alone | no — deterministic |
| `freshness-check/` | Flags evidence naming an older tool/software version than the newest seen | no — deterministic |
| `claim-validation/` | Whether a factual claim in a script is supported, disputed or needs the creator's own verification | mostly deterministic; an optional model second opinion can never override a deterministic failure |

Each `SKILL.md` names its exact code location, input/output shape, model
requirement (if any), failure behaviour and known limitations — read it
before changing the function it describes, and update it in the same change
when the behaviour changes. A skill that fails exposes a real error or an
honest "insufficient evidence" result; none of them fabricate a passing
result to keep a pipeline run moving.

Not yet built: a Settings/admin page listing every skill's version and
last-run status with a "run a real test" button. Extend the existing
Pipeline Center catalog (`api/app/pipeline_catalog.py`, `GET /pipelines`) for
this — it is already an honest read-only projection of real pipeline state,
not a second one.
