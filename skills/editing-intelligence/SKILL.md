---
name: Editing intelligence
version: 1.0.0
summary: Enqueues moment detection for a recording; the detect and score stages run on the worker. No separate edit selector exists yet.
model: none (worker VISION_INFERENCE optional)
---

# Editing intelligence

`editing-intelligence` · v1.0.0 · none (worker VISION_INFERENCE optional).

## What it decides

That a recording should be scanned for moments. `api/app/studio.py:detect` clears prior candidates and queues a detect_moments job; the worker's worker/clip/detect.py:detect_moments does the actual detection.

## Inputs

recording_id, top_n

## Outputs

{state: queued}; job kind detect_moments

## Model routing

none in the API; the worker may use vision inference

## Evidence requirements

the stored recording; worker audio energy, scene changes and transcript markers

## Validation rules

recording ownership; prior queued or running detect jobs for that recording are cleared

## Failure handling

the endpoint only reports the queued state; detection failures surface in run progress

## Known limitations

NOT-YET-EXECUTED: no intelligent edit selection beyond moment detection and the clip-scoring skill. The manifest's editing intelligence is not built.

## Success metrics

candidates per recording, selection rate

## Fixtures

tests/unit/test_clip_units.py, tests/unit/test_selection.py

Code target: `app.studio:detect`.
