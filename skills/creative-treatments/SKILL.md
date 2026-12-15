---
name: Creative treatments
version: 1.0.0
summary: The ten canonical story treatments — real plan properties (opening, pacing, camera, graphics, narration, ending), not labels — and the reversible commands that apply one.
model: none
---

# Creative treatments

`creative-treatments` · v1.0.0 · none.

## What it decides

Which of the ten formats a video uses, and what that choice changes on the
timeline. A treatment is a set of plan properties, so two treatments produce
different openings, pacing, camera behaviour, graphics, narration and endings —
not the same video with a different name.

## Where the rules live

- `api/app/treatment.py:FORMATS` — ten formats: `entertaining_invention`,
  `product_demo`, `tech_discovery`, `visual_comparison`, `creative_challenge`,
  `software_walkthrough`, `mini_documentary`, `educational_explanation`,
  `before_after`, `genuine_reaction`. Each carries `viewer_experience`, `tone`,
  `opening`, `style`, `camera_style`, `pacing`, `narration`, `captions`,
  `graphics`, `audio`, `ending`, `output` and matching `signals`.
- `api/app/treatment.py:propose(context)` — scores the formats against real
  signals (opportunity type, keywords, transcript, duration, platform, aspect)
  and records each match as evidence with the value that produced it. No signal
  means a low-confidence default, never a fabricated justification.
- `api/app/treatment.py:treatment_commands` → `set_treatment`, `set_style`,
  `set_camera_settings`; `creative_director.professional_proposal` assembles the
  full change set and applies it through `editing.apply_transaction`.

## Inputs

idea, script, recording, transcript, platform, aspect

## Outputs

{format_id, label, treatment, rationale, evidence, confidence, alternatives}

## Model routing

none (deterministic scoring)

## Evidence requirements

each matched signal is recorded with its value; unmatched formats are not
justified

## Validation rules

an unknown format id raises; `manual` camera is never silently defaulted

## Failure handling

no context returns the default format with low confidence, honestly labelled

## Known limitations

a lexical/field scorer; it does not watch the video.

## Success metrics

evidence coverage per proposal; distribution across the ten formats

## Fixtures

tests/unit/test_creative_director.py

Code target: `app.treatment:propose`.
