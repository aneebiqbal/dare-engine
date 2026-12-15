---
name: Motion design
version: 1.0.0
summary: Chooses the right graphic for the scene — timer for a challenge, counter for an accumulating result, before/after labels, a highlight on the important region — and keeps every graphic editable and reversible.
model: none
---

# Motion design

`motion-design` · v1.0.0 · none.

## What it decides

Which graphic a scene needs, if any. Graphics exist to improve communication,
not to decorate every scene: a timer only when there is a challenge, a counter
only when a number is spoken, before/after labels only when the transcript says
before and after, a highlight only on the strongest evidence region.

## Where the rules live

- `api/app/graphics.py:KINDS` — `title`, `label`, `callout`, `highlight`,
  `lower_third`, `progress`, `timer`, `counter`, `end_card`; animations `none`,
  `fade`, `rise`, `pop`. `normalize_item` validates every field; `filtergraph`
  writes the ASS/drawbox chain and copies the bundled Noto font into a clean
  `fontsdir`.
- `api/app/creative_director.py:graphics_commands` — the deterministic scene
  rules above. Existing graphics are preserved, never overwritten.
- `api/app/editing.py` — `add_graphic`, `modify_graphic`, `remove_graphic`,
  `clear_graphics`, `set_graphics`; the timeline carries every property and the
  plan version restores it exactly on undo.

## Inputs

plan, context (title, transcript, camera regions), treatment format

## Outputs

a list of graphic commands, or an explicit "keep the existing graphics"

## Model routing

none

## Evidence requirements

each graphic cites the field that triggered it (a spoken number, a step cue, a
region id)

## Validation rules

font sizes are fractions of the canvas width; an unknown kind raises; an empty
block returns no filter

## Failure handling

a graphics failure is recorded in the render metadata and never fails the export

## Known limitations

no dedicated before/after or comparison kind — those use the generic `label`.

## Success metrics

graphics per scene; uptake of proposed graphics; render failure rate

## Fixtures

tests/unit/test_graphics.py, tests/unit/test_creative_director.py

Code target: `app.graphics:filtergraph`.
