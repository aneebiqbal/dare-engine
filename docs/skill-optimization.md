# Skill optimisation: DSPy/MIPROv2 assessment and the in-house optimiser

Round 4, agent F. Question: should ClipDesk adopt DSPy (and its MIPROv2
optimiser) to improve skills, given local models only (qwen2.5-coder:14b on a
shared 36 GB Mac, Ollama)?

## What MIPROv2 does (dspy.ai, `api/optimizers/MIPROv2`)

- Optimises a DSPy *program* (modules built from `dspy.Signature`s /
  `dspy.Predict`), jointly searching **instructions** and **few-shot
  demonstrations** per predictor; can also run instruction-only (zero-shot).
- Three phases: (1) bootstrap demos by running the program on training
  examples and keeping outputs that pass the metric; (2) a `prompt_model`
  proposes instruction candidates from a dataset summary, the program code,
  the demos and a sampled "tip"; (3) Bayesian optimisation over `num_trials`
  trials picks the best instruction + demo combination, scoring each trial on
  a validation minibatch (`minibatch=True`, `minibatch_size=35`, full
  evaluation every `minibatch_full_eval_steps=5`).
- Inputs: `metric` (constructor), `trainset` and optional `valset`
  (`compile`). `auto="light"|"medium"|"heavy"` sets `num_candidates`/
  `num_trials`; otherwise both must be given. Defaults include
  `max_bootstrapped_demos=4`, `max_labeled_demos=4`, `seed=9`,
  `init_temperature=1.0`.
- Models: `prompt_model` and `task_model` default to `dspy.settings.lm`
  (`dspy.configure(lm=dspy.LM(...))`). DSPy's `LM` goes through LiteLLM, which
  can address a local Ollama model (`ollama_chat/<model>` with an `api_base`);
  the MIPROv2 page itself only shows a hosted-model example.

## Fit with ClipDesk today

| Factor | Finding |
| --- | --- |
| Program shape | ClipDesk prompts are hand-built strings sent through `app.ai.run_ai` with strict JSON schemas, budgets, durable worker jobs and the remote-inference queue. None are DSPy modules. Adopting MIPROv2 means re-expressing ideation/script stages as DSPy programs *and* routing DSPy's LM calls through our worker queue and budget guards, or bypassing them (not acceptable). |
| What is tunable now | Of the 10 registered skills, the tunable ones are deterministic (title-validation, feasibility-check, originality-check, curiosity-check openers, preference-learning step). Their parameters are thresholds and phrase lists — there is no prompt for MIPROv2 to optimise. |
| Cost on local hardware | Even `auto="light"` runs instruction proposal + many trials × a validation minibatch through the task model. On qwen2.5-coder:14b (tens of seconds per ideation call measured in earlier rounds) one optimisation would occupy the shared machine for hours and compete with the live worker. |
| Data | MIPROv2 is meant for hundreds of examples; our labelled sets are 5–129 cases. With so few, bootstrapped few-shot is the realistic DSPy option, and that is simple to do in-house. |
| Safety | An optimiser that rewrites instructions freely conflicts with the round's rules (no self-modification, no removal of safety gates). Any adoption would still need our bounds check, review checklist and owner approval around it. |

**Decision: do not add `dspy` now.** It is not justified until (a) a skill's
core is a model prompt with a declared `text`/`examples` parameter, (b) a
labelled set of ≥ ~100 cases exists for it, and (c) the optimisation can run
through the worker queue under the existing budget guards (or on a
dedicated machine). The in-house optimiser below covers what is tunable
today, and its interfaces (train/eval split, metric, bounded params,
candidate → review → approval) are the same ones a DSPy optimiser would plug
into later: a MIPROv2 run would simply produce the `params` (instruction text
+ examples) of a candidate version.

## In-house optimiser (`api/app/skills/improvement.py`)

1. **Detect** (`GET /admin/skills/improvement`): from real records only —
   production execution failure rate (≥ 20 % over ≥ 10 runs) and decisions
   contradicted by the creator's explicit feedback (e.g. a title the creator
   marked "too generic" that title-validation passed). No feedback → nothing
   detected; silence is never a signal.
2. **Analyse**: recurring defects and shared phrasing among the failing train
   cases.
3. **Propose** (`POST /admin/skills/{name}/proposals`): train = fixture
   `train` split + feedback-derived cases; coordinate search over numeric
   bounds and greedy addition of plain phrases (from failing "should fail"
   titles that no "should pass" title contains); objective = train accuracy;
   ties keep the smaller change. The `eval` split is asserted disjoint and is
   never seen by the search.
4. **Evaluate** active vs candidate on the fixed eval split (recorded as
   `purpose=evaluation` executions).
5. **Review checklist** (stored with the version): params within bounds; only
   declared params change; no instructions/URLs/code/secret-like strings in
   text params; not integrity-critical; all safety cases pass (train and
   eval); no eval accuracy regression; no eval case that passed now fails;
   cannot change any claim status.
6. **Owner approval**: `POST /admin/skills/{name}/versions/{v}/activate` with
   `{"confirm": true}` (admin only). Reject and rollback endpoints exist; the
   manifest defaults stay addressable as the `baseline` version.

Prompt-text/example parameters (`text`, `examples` types) are supported by the
bounds check and review, but no current skill declares one, so the optimiser
does not yet generate them; a bootstrapped-few-shot step (keep train outputs
that pass the metric as examples, bounded count/length) is the next addition
when a model-backed skill declares an `examples` parameter.
