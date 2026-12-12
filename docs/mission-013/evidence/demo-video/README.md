# Mission 013 engineering demonstration video

`short.mp4` is a real file assembled locally by Clipdesk's own render path
(`worker/clip/engine.py`, `libx264` + `aac`, 1080×1920, ~11 s, 1.06 MB) from the
repo-owned synthetic stand-in fixture `tests/fixtures/standin_speech_45s.mp4`.

It is an **engineering demonstration of the media pipeline**, not a video
recorded or approved by the channel owner. The owner's participation remains a
separate human action. No copyrighted footage was used; no result was invented.

Produced with:

```
PYTHONPATH=worker:shared .venv/bin/python -m clip.cli \
  tests/fixtures/standin_speech_45s.mp4 --start 5 --end 32 \
  --card docs/mission-013/demo-card.json \
  --out-dir docs/mission-013/evidence/demo-video --result 0:32
```

`metadata.json`, `captions.srt` and `thumb.jpg` are the render outputs.
