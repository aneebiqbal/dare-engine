---
name: Automatic editing
version: 1.0.0
summary: Assembles a creator's real footage into a playable first draft from a persisted editing plan, honestly reporting missing media.
model: none
---

# Automatic editing

`automatic-editing` · v1.0.0 · no model.

## What it decides

Given one idea and its real recording, what is the first editable assembly?
`api/app/draft.py` answers deterministically. It builds a plan from the stored
recording plan's scene timings (or accepts a creator-edited plan), then renders
the named source windows into one 9:16 file with the narration burned as
captions and an SRT sidecar.

## Inputs

idea (with `recording_id`, script, concept), optional creator-edited plan.

## Outputs

`plan`: source recording, ordered items (source window, timeline window, caption,
narration), `missing` shots, `planned_duration_seconds`, `basis`.
`draft`: `state` (pending|ready|failed), `video_key`, `duration_seconds`, `error`.

## The rules that matter

1. **No footage, no video.** With no recording the plan says so; the route
   returns 409 and nothing is rendered. A placeholder is never produced.
2. **A planned shot outside the real recording is clamped and flagged**, or
   listed under `missing` when there is no media at all. It is never silently
   dropped.
3. **The plan is persisted with the draft.** A render is reproducible and a
   creator edit is a new plan, not a re-guess.
4. **A failure is stored verbatim** as `state='failed'` with a plain reason.

## Validation

`tests/unit/test_draft.py` builds a real ffmpeg file and probes the output
(codec types, duration, caption count), and asserts the missing-source path
raises rather than returning a fake.

## Known limitations

- The plan windows come from planned scene timings, not measured scene changes;
  a recording whose real cuts differ from the plan is clamped, not re-detected.
- One source recording per draft. Multi-camera and separate voiceover tracks are
  not mixed here.
- Captions are burned with libass defaults; no per-creator caption template yet.

## What motivated it

Mission 014 prepared a working demonstration, a recording coach and a cut list,
but the last step — a real playable file — was never exercised because the owner
had not recorded. This skill closes that gap and is the smallest honest version:
real footage in, one playable draft out.
