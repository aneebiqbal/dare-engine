---
name: Camera intelligence
version: 1.0.0
summary: Turns pointer evidence into camera moves — five validated styles, zoom regions that follow real clicks and dwell, and the FFmpeg geometry that renders them.
model: none
---

# Camera intelligence

`camera-intelligence` · v1.0.0 · none.

## What it decides

Where the camera looks and how it moves. Regions come from evidence — click
clusters, dwell, transcript cues, marks — never from a fixed decoration. The
same recording renders differently under each style.

## Where the rules live

- `api/app/camera.py:CAMERA_STYLES` — `subtle`, `natural`, `dynamic`,
  `presentation`, `manual`; each a validated configuration (`default_level`,
  `min_level`, `max_zoom`, `transition`, `merge_gap`, `lead_in`, `hold`,
  `min_duration`, `min_gap`). `manual` is `enabled: False` and produces no move.
- `suggest_regions` → `clamp_regions` → `sequence_regions` — evidence to regions,
  merged by focus distance, pruned to the style's limit, delayed by `lead_in`.
- `regions_for_content` + `zoom_filtergraph` — the regions become one
  `zoompan` filter; `camera_path_at` is the authoritative rectangle shared by
  the cursor overlay, webcam and preview, so what the creator sees is what the
  export renders.
- `api/app/creative_director.py:camera_style_commands` — `set_camera_settings`
  plus `clear_zooms`/`add_zoom`, preserving manual regions.

## Inputs

cursor telemetry, dwell, marks, transcript, duration, style id or config

## Outputs

regions `{id, start, end, zoom, focus_x, focus_y, reason, confidence}`

## Model routing

none

## Evidence requirements

regions carry the reason that produced them; no telemetry means no regions

## Validation rules

focus is clamped inside the zoomed frame; a region shorter than 0.8 s or below
1.2x is dropped; an unknown style raises

## Failure handling

no evidence returns an empty region list, never an invented move

## Known limitations

region generation uses only `transition`, `easing` and `enabled` from a style;
the rest shape generation at propose time and are not re-applied to an existing
region list.

## Success metrics

zoom count and magnification per style; camera travel in pixels

## Fixtures

tests/unit/test_camera.py, tests/unit/test_creative_director.py,
scripts/mission021_camera_styles.py

Code target: `app.camera:style_config`.
