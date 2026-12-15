---
name: Simple speaking
version: 1.0.0
summary: Turns a script line into something a person can actually say — one thought per line, exact/easier/shortest variants, talking points, or no narration at all.
model: none
---

# Simple speaking

`simple-speaking` · v1.0.0 · none.

## What it decides

How a line is spoken. A script written for the page is not a script written for
the mouth: one thought per line, ordinary words, no forced jokes and no
artificial drama.

## Where the rules live

- `api/app/narration.py:simplify` / `shorter` — shorten a caption to a spoken
  line; `talking_points` returns bullets instead of a sentence.
- `api/app/creator_execution.py:simpler_line`, `talking_points`, `alternatives`,
  `scene_alternatives` — per-line variants and the improvisation frame.
- `api/app/creative_director.py` narration proposal — `set_caption` changes
  grounded in the plan's own captions, applied as a reversible transaction.
- `api/app/scripts.py:scene_direction` — keeps show/action/camera/editing/sound
  off the spoken line.

## Inputs

a script line or caption, creator language preference

## Outputs

{line, easier, shortest, points, improv_frame} or a set_caption change

## Model routing

none. Deliberately deterministic so a creator can predict and edit the result.

## Evidence requirements

the stored line; no transcript required

## Validation rules

a line stays one thought; a variant never changes the factual claim

## Failure handling

no line returns the original unchanged, never a truncated fragment

## Known limitations

a lexical heuristic; it does not hear the delivery.

## Success metrics

longest spoken line (words); variant uptake; narration optional rate

## Fixtures

tests/unit/test_creative_director.py, tests/unit/test_creator_execution.py

Code target: `app.narration:shorter`.
