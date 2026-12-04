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

## Hierarchy

The five skills above are the clip-side tuning surfaces. The registry adds the
research, creative, production and publishing skills, one per pipeline
capability. A skill marked "not built" here has no dedicated code yet; its
registry entry points at the nearest real function and says so.

| Group | Skills |
| --- | --- |
| Research | `creator-intelligence`, `research-planning`, `source-retrieval`, `audience-discovery`, `trend-discovery`, `topic-discovery`, `opportunity-discovery`, `competitor-intelligence` |
| Creative | `creative-invention`, `curiosity-design`, `twist-design` (not built), `humor-development` (not built), `originality-check`, `feasibility-check`, `creative-criticism`, `title-generation`, `thumbnail-direction` |
| Script and story | `storytelling`, `scriptwriting`, `scene-direction`, `fact-checking`, `short-form-adaptation` |
| Production and publishing | `production-planning`, `editing-intelligence` (selector not built), `publishing`, `preference-learning`, `skill-evaluation` (benchmark not built) |

## Registry contract

`skills/registry.json` is the manifest the scanner reads:

```json
{"version": 1, "skills": [{"id", "name", "version", "summary", "model",
  "code", "inputs", "outputs", "evidence", "budget", "validation",
  "failure", "fixtures", "metrics", "job_kinds"}]}
```

- `code` is `module:function` (for example `app.intelligence:ideate`),
  resolved by `api/app/skill_registry.py:_code_exists` to `api/<module>.py`.
  A target whose file is missing is reported `MISSING`; a skill with no code
  target is `NO_CODE_TARGET`. The scanner never marks a skill `ACTIVE`
  without a real file behind it.
- Each `skills/<id>/SKILL.md` carries `name`, `version`, `summary` and `model`
  front matter; the scanner joins it with the manifest entry and adds real job
  counters from the `jobs` queue (`job_kinds`).
- `job_kinds` are the real queue kinds (`research_topic.v2`, `detect_moments`,
  …). An empty list means the skill has no job to count, so its stats are
  null rather than a fabricated zero.
- The five original `SKILL.md` files predate front matter. Until they gain it,
  the scanner falls back to the directory name and `0.0.0` for their display;
  their registry entries carry the real code target and version.
