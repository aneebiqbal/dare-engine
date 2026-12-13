---
name: Creative workshop
version: 1.0.0
summary: Prepares genuinely differentiated, self-contained demonstrations with the authorized local model, validates them, and captures real footage — an actual experience, not an implementation prompt.
model: creative_model
---

# Creative workshop

`creative-workshop` · v1.0.0 · creative_model.

## What it decides

Turns one concept into a real, self-contained, entertaining demonstration. The
authorized local model writes ONE HTML file; deterministic gates reject anything
with an external resource, no control, no script, no visible result or an
unbounded size. The page runs only in the creator's browser — it is served from
the same isolated sandbox as `invention-preparation` and is never executed on the
server.

## Inputs

title, premise, demonstration, visible_result (a concept from the creative
engines or the owner's own ideas)

## Outputs

`scripts/mission015_workshop.py` writes `evidence/workshop/<key>.html` and a
summary with the validation gates.

## Model routing

`settings.creative_model` (default `qwen3.6:35b-mlx`) through the local Ollama
endpoint. No network, no credentials.

## Evidence requirements

the stored concept; the output is validated, not trusted

## Validation rules

no `src`/`href` to an external origin, no `<link>`, at least one `<button>` or
`<input`, a `<script>`, a visible result/status element, under 200 KB

## Failure handling

a candidate that fails a gate is rejected; the run refuses to ship a set with a
failing demo rather than padding

## Known limitations

one HTML file per demonstration; no backend; the model's output is a
demonstration, never a promised result

## Success metrics

demos that pass every gate and survive a real browser drive

## Fixtures

`docs/mission-015/evidence/workshop/` (three mechanisms, three gates clean)

Code target: `scripts/mission015_workshop.py`.
