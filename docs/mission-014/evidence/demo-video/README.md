# Engineering demonstration video — Mission 014

`short.mp4` is a real, playable file rendered by the existing media tooling from
a **repo-owned synthetic demonstration**. It is **not footage recorded by the
channel owner**, and it must never be presented as a finished channel video.

| Field | Value |
| --- | --- |
| File | `short.mp4` |
| Concept | "The Keyboard That Types Too Hard" (Mission 014 package 2) |
| Source | `invention_package.demo_html` — the prepared one-file invention |
| Capture | Playwright Chromium, 1080×1920, real pointer/keyboard interaction |
| Assembly | title card → demonstration → end card, concatenated by ffmpeg |
| Codec | h264 + aac, 30 fps, 11.4 s, ~256 KB |
| Audio | silent (no owner audio; the narration is a caption track, not a voice) |

## What it proves

- The assisted-preparation package can produce a **working** demonstration, not
  a description of one.
- The demonstration can be captured from a real browser at recording size.
- A beginner assembly (title, demonstration, end card) can be rendered locally
  from the captured clips with the existing ffmpeg path.

## What it does not prove

- The owner has not recorded anything. There is no owner footage in this file.
- The narration is the concept's proposed lines; no one has spoken them.
- The result is whatever the demo actually did. Nothing here is a promised
  result.

## Reproduce

```sh
DATABASE_URL=... /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
  scripts/mission014_capture_demo.py \
  --concept docs/mission-014/packages/concept-2.json \
  --out docs/mission-014/evidence/demo-video
```

`metadata.json`, `captions.srt` and `thumb.jpg` are generated with it.
