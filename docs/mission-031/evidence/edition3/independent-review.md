# Independent creative review — mission 031, edition 3

Reviewer method: I did **not** watch continuous playback. I sampled frames at 0, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 8, 10, 12, 15, 16, 20, 24, 26 s, tiled 8 frames spanning 0–2.5 s around the car, and measured 6 s vs 24 s (PSNR 44.2 dB = visually identical). Audio measured with `volumedetect`: max volume −91.0 dB (digital silence). I read all three demo HTML files and their PNGs, `edition.json`, both scripts from Postgres, and the interaction certificates. No writes to anything but this report.

## Verdicts

### 1. `fresh-video-2.mp4` — FAIL, 2/10
A generated engineering capture, honestly labelled as such in `fresh-video-2.meta.json`. As a video it fails:

- **Timeline:** 0–1 s "Ready"; 1–2.5 s rally running; ~2.8 s crash at 12 m (on-screen counter: `best 12 m · crashes 3`); **3–26 s an identical frozen crash frame**. The only change after 3 s is the burned caption swapping at ~15 s to "Watch how my thumb struggles…" while nothing on screen moves. PSNR 6 s vs 24 s = 44.2 dB, i.e. compression noise only.
- **No payoff.** The stored payoff ("One hand works surprisingly well for drifting / Two hands win on precision") never appears. `fresh-video-2.plan.json` itself records `"scene": "Switch"` as missing ("the recording ends before this scene starts"). Runtime 26 s against a 45 s target.
- **Silent** (confirmed), with no music or SFX to carry the dead air; captions are the only voice and simply repeat the narration verbatim.
- **Captions collide with UI**: at 1–4 s the white caption block covers the JUMP/Reset buttons.
- **Hook text unsupported by footage:** caption/narration claims "attaching this custom one-handed controller" and a "thumb" struggling; no hand or controller is ever visible in any sampled frame.
- First 3 s show a dark page and two barriers. Nothing about the left-hand constraint is visible, so the next 10 s are not earned.

### 2. `demo-one-finger-rally.html` — 2/10 as evidence for the premise, 4/10 as a toy
The game is **physically unbeatable**, so the premise cannot be demonstrated:

- `demo-one-finger-rally.html:98` is `car.y += car.vy * dt * 60 / 60;` — the `* 60 / 60` cancels, leaving `vy * dt`. With `vy = -15.5` and gravity 42 px/s², jump apex = 15.5² / (2·42) ≈ **2.9 px**. The intended 60× multiplier is gone.
- `:111` crashes when `car.y + car.h > GROUND - bar.h + 8` (i.e. `car.y > 360`). Ground is 450 and the apex is ~447, so **any** barrier overlap is fatal. The first barrier arrives ~1.8 s after start and cannot be cleared by anyone, one finger or two. The recording's own `crashes 3 / best 12 m` is the proof.
- No steering, no acceleration input, no second hand, no two-hand arm, no side-by-side comparison. A one-button jump runner is a Chrome-dino clone in a racing skin; "one-handed control scheme" adds nothing because the game needs one button anyway.
- The `certified` gate in `demos-interaction.json` only asserts that clicking changes two text strings — it never plays a barrier, so it cannot catch this.

### 3. `demo-native-vs-engine.html` — 3/10
- **Mislabeled:** it benchmarks DOM-div vs canvas particles. It contains no native code, no engine, no mobile build. The concept's claim ("never use native development") is untouched by the demo.
- **Visible defect:** `.dot` has no `top`/`left` until `measureDom` runs (`:79-84`), so the initial state stacks all 400 dots at the pane's top-left corner — exactly what `demo-native-vs-engine.png` shows (one dot, empty pane).
- Measurement is sequential (DOM 3 s, then canvas 3 s), so one pane is dead for half the run; the payoff is two numbers in a table.

### 4. `demo-legacy-engine.html` — 5/10 (best artifact of the three)
- Real checks, run live, with a clear result line ("7 of 8 legacy features still work") and rows that visibly populate — the only genuine visual progression among the demos.
- Still mismatched: it tests browser APIs dated 1995–2017, not an 11-year-old engine or a 2015 codebase; Promise (2015) and WebAssembly (2017) are not "legacy" in the story's sense. The promised "visual map of where the code snaps" does not exist.

### 5. Scripts and edition metadata
- Both fetched scripts contain duplicated-word defects: "The test will will test whether whether…".
- The native-dev script is **future-tense prediction**, not filmable evidence: "will likely feel complicated", "It might crash", "The test will reveal…".
- `edition.json`: the same title and premise appear twice (`a7f95d32` and `7e629c5e`) with different scores; 6 of 11 ideas promise an "understanding", not something watchable; `report.opportunities.state = "failed"` ("the model gave no answer") and 0 ideas saved by pipeline runs, yet 11 ideas are stored — a provenance mismatch.
- `demo-ai-game.html` is placeholder functionality (click cycles canned "Concept Generated / Prototype Built / Game Running"). Do not present it as a working demo.

## Ranked: five biggest weaknesses

1. **The shipped video is 23 of 26 s a frozen crash screen** with no payoff, no second attempt, no comparison, no end card (3–26 s).
2. **One Finger Rally cannot be won** (2.9 px hop vs an unavoidable 54 px barrier), so its own footage contradicts its claim.
3. **All three demos mismatch their concepts** (no hands/comparison; DOM ≠ native; 1995-era APIs ≠ 11-year-old engine).
4. **Opening promises off-screen actions** ("attaching controller", "thumb struggles") that never appear — the first-3-seconds contract is broken.
5. **Craft hygiene:** duplicated words, speculative future-tense narration, captions covering UI, silent audio, 26 s vs 45 s, and a plan that knowingly ships its missing "Switch" beat.

## Three revisions for the strongest concept ("I Built a Game With One Finger")

Its hook is the clearest of the slate and the cheapest to record; the failure is the demonstration, not the idea.

1. **Fix the jump and record the real experiment.** Remove the `* 60 / 60` so a jump clears the barrier, then shoot two genuine attempts on the same track — two hands vs one hand — with a small input overlay showing pressed keys, split-screen, and drift/precision numbers. Make the promised side-by-side comparison the payoff instead of a 12 m crash.
2. **Rebuild the opening around visible constraint.** Second 0: one hand on the device in frame. Seconds 1–3: the car already mid-corner or mid-jump. Delete the 15 s "pulling up the prototype / attaching the controller" narration unless the controller is actually on camera; cut every static hold; target ~30 s.
3. **Align title, demo and claim.** Either add steering and acceleration so "racing game" is true, or re-title honestly as a one-button challenge and keep the single finger visible in-frame. Do not say "I built" unless the build is shown, and do not caption a thumb that is never on screen.

Skipped: full continuous playback (sampled only), interactive play of the demos in a browser (reasoned from source plus the supplied Chromium gate logs). | Risk: the jump-physics conclusion is arithmetic from the source; if a build step patches that file elsewhere, weakness 2 would need re-checking.
