# Mission 015 — three complete workshop videos

Three genuinely different technical demonstration videos, rendered by the real
draft pipeline from real screen footage captured in a browser.

| Video | Mechanism | Format | Draft | Clips | Captions |
| --- | --- | --- | --- | --- | --- |
| `slot/` | `build_ridiculous` — a slot machine that refuses to pay out | invention | 10.04 s, 1080×1920 h264+aac | 5 | 5 |
| `chaos/` | `five_minute_challenge` — a cursor that fights back | challenge | 10.04 s | 5 | 5 |
| `sorting/` | `visually_satisfying` — a grid that sorts itself | transformation | 10.04 s | 5 | 5 |

Each folder has `draft.mp4`, `captions.srt`, `metadata.json` (the persisted
editing plan), four inspection frames and `critic.json` (the independent,
timestamped review).

## How they were made

1. `scripts/mission015_workshop.py` — the authorized local model writes one
   self-contained HTML demonstration per concept; `app.workshop.validate_demo`
   rejects any page with an external resource, no control, no script, no visible
   result or an unbounded size. All three passed every gate.
2. `scripts/mission015_capture_videos.py` — each demonstration is opened in a real
   browser at 1080×1920 and driven through its actual controls while Playwright
   records. Title and end cards are real HTML, recorded the same way.
3. `scripts/mission015_render_videos.py` — the captured footage is attached to a
   real idea as its recording; the persisted editing plan is built from the idea's
   scene timings; `app.draft.assemble` renders it with the narration burned as
   captions and an SRT sidecar.
4. `scripts/mission015_critic.py` — eight frames per export, with timestamps, are
   shown to the local vision-language model. It reviews only what is on screen.

## Honest labels

This is **engineering demonstration footage** generated from repo-owned
demonstrations. It is **not owner footage**; the owner has not recorded anything.
The results are whatever the pages actually computed. No outcome is invented.
