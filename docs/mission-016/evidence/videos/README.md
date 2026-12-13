# Mission 016 — three complete multi-clip videos

Three ~30-second videos, each assembled from **two separately recorded takes** of a
real working demonstration, with burned captions and an authorized synthetic
narration track. Rendered by the durable pipeline (`app.draft.assemble`,
multi-source).

| Video | Mechanism | Duration | Clips | Takes | Narration |
| --- | --- | --- | --- | --- | --- |
| `slot/` | `build_ridiculous` — a slot machine that refuses to pay | 30.0 s | 6 | 2 | synthetic (macOS `say`), labelled |
| `chaos/` | `five_minute_challenge` — a cursor that fights back | 30.0 s | 6 | 2 | synthetic, labelled |
| `sorting/` | `visually_satisfying` — a grid that sorts itself | 30.0 s | 6 | 2 | synthetic, labelled |

Each folder has `draft.mp4` (captions only), `with-narration.mp4` (the synthetic
narration muxed over the same picture), `captions.srt` and `metadata.json` (the
persisted editing plan and its real source windows).

## How they were made

1. `scripts/mission016_videos.py` records two takes of each workshop
   demonstration at 1080×1920 while driving the real controls.
2. It builds a six-item plan whose windows alternate between the two takes —
   non-contiguous selections, reordered.
3. `app.draft.assemble` renders the plan from both sources at once (multi-source
   assembly) and burns the captions.
4. The five narration lines are spoken by the authorized macOS voice and muxed
   as a separate track; the file is labelled synthetic.
5. `scripts/mission015_critic.py` reviewed dense timestamped frames of each
   export (all three `watch=yes`), and the audio was measured
   (`mean ≈ −16 dB`, `max ≈ −1.6 dB` — no clipping).

## Honest labels

This is **engineering demonstration footage** generated from repo-owned
demonstrations. It is **not owner footage**, and the narration is **synthetic**,
not the owner's voice. No outcome is invented; every result is whatever the page
actually computed. The three are ~30 s, not 60 s: the material is a simple
demonstration and stretching it would be padding.
