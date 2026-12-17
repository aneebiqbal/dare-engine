---
name: Creative invention
version: 1.2.0
summary: Generates a cited concept pool that answers the seven viewer-experience questions, declares what kind of experiment it is, survives an independent viewer critic, and rejects tutorials and explanations disguised as experiments.
model: creative_model|script_model
---

# Creative invention

`creative-invention` · v1.2.0 · creative_model|script_model.

## Independent viewer critic (v1.2.0)

The model's own draft is not the last word. `creative.viewer_critic` reads the
finished candidate as a **viewer**, not as the researcher who found the
evidence, and asks eight questions (`api/app/creative.py:viewer_critic`):

1. Would a stranger voluntarily watch this?
2. What visually interesting thing happens on screen?
3. Is the premise understandable in one sentence?
4. Is the outcome genuinely uncertain or surprising?
5. Can an ordinary creator record it in one session?
6. Can it be filmed without unnecessary speaking?
7. Is there a satisfying payoff?
8. Has this exact experience already been suggested?

The critic is deterministic and never calls a model. `voluntary_watch`,
`visual_interest`, `premise_clarity` and `payoff` are critical: any one failing
means the concept cannot lead, no matter what archetype it declares. The
refinement pass reads `weaknesses` as its fix list. A concept may not earn the
viewer-experience exemption by changing its archetype: the exemption requires
an observable experiment **class** and an observable result.

## What kind of experiment is this? (v1.2.0)

`experiment_class` is declared on every candidate, and an undeclared concept is
honestly read as a `VISUAL_EXPLANATION`:

| Class | Preparation and evidence required |
| --- | --- |
| `REAL_TOOL_EXPERIMENT` | the actual tool or system is opened and run on camera; the result is measured or observed, never quoted |
| `ORIGINAL_INTERACTIVE_INVENTION` | Workshop is the primary medium; the page is interactive and certified |
| `ILLUSTRATIVE_SIMULATION` | labelled a simulation; may entertain or explain, may never claim a real result |
| `SOFTWARE_COMPARISON` | the same task on real software, same inputs, results shown |
| `VISUAL_EXPLANATION` | an explanation with a visible artifact; not an experiment |
| `CREATIVE_CHALLENGE` | a rule the creator must obey on screen, with a watchable win condition |

A simulation presented as proof of real software behaviour is a hard gate
(`simulation_as_proof`). A real experiment uses the real tool where feasible.

## Viewer-experience contract (v1.1.0)

A technically interesting subject is not a video. Every candidate must answer,
in its fields (`api/app/creative.py:concept_instruction`,
`CONCEPT_FIELDS`):

1. **What will viewers see?** the main visual on screen, not the subject.
2. **What actually happens?** the event that unfolds.
3. **What changes?** the visible difference from beginning to end.
4. **What creates curiosity?** the open question, never the conclusion.
5. **What is surprising?** the turn, failure or number that contradicts the
   viewer's assumption (`surprise`).
6. **What is the payoff?** why it is worth watching to the end.
7. **What must the creator physically do?** the concrete on-camera actions
   (`creator_action`: which app, what is typed, clicked, held up).

A candidate that cannot answer one of the seven is not ready. The generation
contract requires `surprise` and `creator_action`.

## Mechanisms (v1.2.0)

An edition is not five variations of one act. `playbook.CREATIVE_MECHANISMS`
names sixteen mechanisms; selection keeps at most two ideas per mechanism while
a different mechanism is available. Prefer a mix across: original inventions,
real software experiments, unexpected comparisons, technology challenges,
useful discoveries, visual transformations, relatable humor, creative coding,
unexpected automation, and interactive experiences.

### Prioritised subjects (Mission 031)

Unexpected software discoveries, original inventions, visual experiments,
creative challenges, everyday technology humor, surprising comparisons,
interesting new tools, unusual automation, useful transformations, and
technology misconceptions tested honestly.

### Rejected subjects

Generic AI news, abstract patent explanations, dense tutorials, academic
subjects with no visual payoff, complicated scripts, repeated browser gimmicks,
and ideas whose production effort is unrealistic for this creator. The creator
must understand what to make within one minute.

## What it decides

The creative invention lab. `api/app/invention.py:execute_lab_run` reads `playbook.creative_dna` and `playbook.CREATIVE_MECHANISMS`. A deep run asks for 10-16 premises. Quick and daily stay smaller because a 16-candidate reply measured about 8 minutes and missed a 300s budget. The run rejects broad, tutorial, technical-explainer, and empty-humor concepts, applies the critic, scores, and selects 4 on a quick run or 5 otherwise.

## Inputs

run_id, topic_id, user, optional job_id, mode

## Outputs

lab_run status plus persisted concepts and rejections with reasons

## Model routing

settings.creative_model or settings.script_model for the pool; creative.critique for the critic pass

## Evidence requirements

stored evidence for the topic, prior lab concepts and creator context

## Validation rules

reject_broad, dedupe_pool, apply_critic, score_concept, select_concepts

## Failure handling

a fallback or empty pool fails the run with the real reason; never padded

## Known limitations

selection is deterministic scoring; the critic is one bounded model pass. The lab is a separate queue kind (lab_invent.v1), not a research run.

## Success metrics

pool size, rejected broad/duplicate/critic, selected count

## Fixtures

tests/unit/test_invention.py

Code target: `app.invention:execute_lab_run`.

### Assisted preparation handoff (Mission 014)

A selected lab concept is a subject, not a build. The lab hands it to
`invention-preparation` (`api/app/invention_package.py`), which produces the
minimum viable invention, its exact functionality, a simple visual design, the
tools, a ready-to-paste coding-agent prompt, demonstration steps, recording
opportunities and a test procedure — and, for mechanisms with a real widget, a
working self-contained demo. The workflow is demonstration-first:
invent → prepare → try → capture → observe → narrate → edit → finish. A script
is never a prerequisite for starting.
