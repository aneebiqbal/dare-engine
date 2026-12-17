# Model benchmark — Mission 031

## Method

`scripts/bench_clipdesk_models.py` replays the 30 stored Clipdesk prompts in
`benchmarks/datasets/model_router_tasks.json` against each model, at the context
window `shared/llm.CONTEXT_BUDGETS` assigns to that job kind. It records time to
first token, generation tok/s, wall time, JSON validity, schema validity and
spoken-word counts. Nothing is synthesised for the probe: the prompts are real
production prompts.

The creative comparison runs the real `intelligence.generate_with_user` contract
(`SYSTEM` + `creative.concept_instruction` + `CANDIDATE_GENERATE_SCHEMA`) on one
real topic with its real stored evidence, then scores every returned concept with
the production deterministic gates (`creative.defects`). Raw rows:
`creative-model-comparison.jsonl`.

## Environment caveat (read this before quoting a number)

The host is a shared 38.7 GB M3 Max running several Docker stacks and other
agents during the run. `vm.loadavg` ranged from 6 to 19. Wall time and tok/s are
therefore **not** clean performance measurements; they are recorded for honesty,
not as a speed ranking. Load-bearing findings are the schema-validity and
defect counts, which do not depend on speed.

## Stored-task sweep (partial)

`benchmarks/results/mission031_tasks.jsonl` (34 of 60 planned calls completed
before the host load made the sweep impractical):

| Model | Calls | Schema-valid | Median tok/s |
| --- | --- | --- | --- |
| `qwen3:4b` | 30 | 30 | 76.2 |
| `qwen3:8b` | 4 | 4 | 18.2 |

Both models satisfied the production JSON schemas on every task they completed.
The 8B sweep did not finish; no claim is made about its overall validity rate.

## Creative contract comparison (5 trials, identical prompt)

| Model | Trials | Concepts | Defect-free concepts | Walls |
| --- | --- | --- | --- | --- |
| `qwen3:4b` | 3 | 6 | 3 | 316 s / 49 s / 69 s |
| `qwen3:8b` | 2 | 4 | 2 | 232 s / 129 s |

Defects seen: `EMPTY_HUMOR`, `SPOILED_HOOK`, `COPIED_CONCEPT`,
`GENERIC_TOPIC`, `TECHNICAL_EXPLANATION`.

**Honest conclusion.** On identical Clipdesk creative work, the two models
produced comparable concept quality under real load (50% vs 50% defect-free).
The 8B was *slower* here, not faster, because the host was saturated. Nothing in
this data shows the 8B producing better concepts than the 4B on this topic.

What the 8B buys is **fit**: at 5.80 GB measured it is the smallest declared
creative model that can serve a 16 GB machine, where the 27B/35B do not fit. The
registry therefore lists it as creative with a lower quality score than the
large models, so routing still prefers a larger model whenever one fits. It is
not presented as equivalent or superior quality.

## Routing policy chosen from the data

* Selection compares `footprint + 2 GB headroom` against free memory, using
  **measured** footprints, never parameter counts.
* A resident model is reusable regardless of headroom (its cost is already paid).
* A creative stage whose chain has no fitting model returns `None`: it parks or
  defers honestly. It never substitutes a non-creative model.
* On battery, a capability whose chain includes a small model (coding, vision)
  falls back to a model within the 4 GB small-model budget; creative keeps
  deferring because its chain has no smaller creative model below the threshold.
