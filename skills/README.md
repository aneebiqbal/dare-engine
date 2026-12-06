# Skills

Each directory is one **executable skill**: a versioned, schema-checked,
budgeted and recorded pipeline decision.

```
skills/<name>/
  SKILL.md          what it decides, code, failure behaviour, limitations (Agent Skills frontmatter)
  skill.json        manifest: version, input/output JSON schema, allowed tools, evidence
                    requirement, model routing hint, budget, failure policy, bounded params,
                    validation, metrics, implementation pointer
  eval/cases.jsonl  fixed benchmark with a train/eval split (where an offline benchmark exists)
```

The runtime is `api/app/skills/` (`app.skills.run(name, inputs, ctx)`); every
execution writes a `skill_executions` row (migration 0096) and shows up with
real counts, success rate, p50/p95 duration and last error in `GET /skills`
and the Pipeline Center. How to add one: `docs/skills-authoring.md`. How
improvement works (and why DSPy is not adopted yet): `docs/skill-optimization.md`.

| Skill | Decides | Model | Executes from | Benchmark |
| --- | --- | --- | --- | --- |
| `candidate-qualification/` | which concepts survive the ideation tournament | yes (≤ 3 rounds + tournament) | research run, ideate stage | none offline (needs a model) |
| `curiosity-check/` | rejects curiosity made by sensational phrasing alone | no | research run, after ideation | 6 train / 4 eval |
| `freshness-check/` | version drift in software evidence | no | research run, gap stage | 3 / 2 |
| `claim-validation/` | claim-level review of the script | no | script stage | 129 real labelled claims (hash split) |
| `fact-check/` | optional model second opinion on claims (cannot override a failure) | yes (1 call) | script stage when enabled | none offline |
| `clip-scoring/` | which transcript moments become clips | yes | media worker (records its own executions) | none offline |
| `originality-check/` | near-duplicate premises vs the channel's ideas | no | research run annotation | 3 / 2 |
| `feasibility-check/` | easy / moderate / hard to record | no | research run annotation | 2 / 2 |
| `title-validation/` | generic / sensational / vague titles | no | research run annotation | 24 / 12 |
| `preference-learning/` | what one explicit feedback signal teaches | no | idea feedback route | 4 / 3 |

Rules: a skill that fails exposes a real error or an honest "insufficient
evidence" result; none fabricate a passing result. Improvement candidates may
change only declared, bounded parameters, are evaluated on a held-out split
and need explicit owner approval to activate; claim-validation and fact-check
are never tuned automatically.
