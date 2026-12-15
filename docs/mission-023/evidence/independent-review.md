# Independent creative review — Mission 023 creator videos

## Modality

Frame-sampled review. I extracted 12–13 frames per video with `ffmpeg` at opening, first
action, mid-progression, payoff and ending timestamps (plus targeted 2–4× crops of the
buttons, the game board and the frame edges), and read every frame as an image. I read
`videos/summary.json` for metadata and probed streams with `ffprobe`/`volumedetect`/
`silencedetect`. **No `.srt` sidecars and no `<name>.render/metadata.json` exist** — the
captions are burned in, so caption text and timing below are read off the frames and are
approximate (marked `~`). I did **not** watch full playback, and I did not listen to the
narration: narration claims are limited to stream duration, silence gaps and loudness.
No human audience feedback, no engagement data, no A/B testing. Anything about voice
quality, accent, warmth or performance is out of scope and not assessed.

The implementer's own frames in `videos/review/` were not used; all frames here are my own
extractions under `/tmp/m023-review/`.

---

## 1. meeting_multiplier.mp4 — "The Email That Became a Meeting" (30.4s, 8 captions)

**Verdict: watchable.** Best escalation of the three; weakest opening.

| timestamp | finding | severity | suggested fix |
|---|---|---|---|
| 0.0–3.5s | Fully static: email card + empty calendar, no motion. The premise is carried entirely by the caption "I wrote a button that sends email." Nothing visual happens in the first three seconds. | medium | Open on the calendar with a slow push-in, or start with the send click; do not spend 3.5s on a still image. |
| 0.0–30.4s | The page header (H1 "The Email That Became a Meeting" and the "0 meetings created" counter) is never visible — the top strip of the frame is black. The demo is captured scrolled/clipped. | medium | Capture the page unscrolled, or reframe so the title/counter is in frame. |
| ~4.2–6.5s | The primary button label is unreadable: a white block sits over the "E" so it reads "SEND ▮MAIL". Persists ~2.3s. | medium | Remove the pointer artefact, or offset it so it never lands on label text. |
| ~7.5s | A lime circular pointer dot appears in empty space at the left panel (~x325,y455), not on any control. | low | Same as above — make the pointer invisible when idle. |
| ~11–20s | The pointer dot parks on the button and erases the "A": "SEND ●GAIN" instead of "SEND AGAIN". | medium | Same root fix. |
| ~8–17s | Strong section: each click adds meetings, green then coral, calendar fills. Caption "Then every meeting schedules another." Visual storytelling works here. | — (positive) | — |
| ~20–30s | At the wall stage the event cards stack with overlapping text ("Pre-sync" printed over "Align on sync", etc.). Reads as noise; individual meetings are no longer legible. | low | Cap the stack or fade older cards so the wall reads as density, not as double-printed text. |
| ~23–30.4s | Final state label is unreadable: the pointer dot covers "LE" → "THE CA●NDAR IS FULL". | medium | Same root fix. |
| ~27.6–30.4s | Audio stream ends at 27.585s; the closing caption "None of them needed." (~29.2–30.4s) plays over 2.8s of total silence. The payoff line is unvoiced. | medium | Either narrate the last line or trim the silent tail so the last caption lands on speech. |
| whole | Narration only, no music or SFX; 1.7–3.3s of digital silence between lines (measured −91 dB in gaps). Overall mean −22 dB, max −4.7 dB (no clipping). | low | Add a low music bed or tighten the gaps; dead air reads as a rendering error. |
| whole | Camera is static for the full 30s (metadata: 0 camera regions). The calendar fill is the only motion. | medium | A slow push-in as the calendar fills would sell the accumulation. |
| whole | Captions are large, white with a black outline, readable at 1080p throughout. 8 captions. | — (positive) | — |

**Most material weakness:** the first 3.5s is a still image and the premise exists only in the
caption — compounded by a pointer artefact that repeatedly covers the UI labels.

---

## 2. colour_outlier.mp4 — "The Colour That Should Not Exist" (33.6s, 12 captions)

**Verdict: weak.** The central visual premise does not read.

| timestamp | finding | severity | suggested fix |
|---|---|---|---|
| 0.0–2.5s | Two identical static frames. Caption says "144 tiles. One is a different shade." but the board is an empty dark rectangle — no tiles, no motion. The first three seconds establishes nothing visual. | high | Start on a populated board. |
| 0.5–33.6s | The page title "The Colour That Should Not Exist" is off-frame (above); only the bottom half of the subtitle "144 tiles. One is a slightly different shade…" is visible, clipped at the top edge. | medium | Unscrolled capture / reframe. |
| 0.5–33.6s | The 144-tile grid is never visible. Tiles have no border or gap, so the board renders as one flat grey field with (early rounds) a single lighter square. "144 tiles" is not visually supported at any point. | high | Give tiles a 1–2px gap/border, or render the board larger. |
| whole | Board is ~700px wide centred in 1920px → roughly 36% of the frame width; large black margins left/right. | medium | Scale the board up / crop the frame to the content. |
| ~5s | Pointer dot covers the button label: "PLA●ING" instead of "PLAYING". | medium | Same pointer fix. |
| ~8–17s | Round 2–3: the odd tile is faintly lighter (visible in crops at ~x820,y470 at 14s). Round 1 (~5s) is the only round where the difference is clearly visible. | medium | Raise `DIFF` or add a subtle grid so the difference survives 1080p. |
| ~20–26s | Rounds 4–5: the odd tile is effectively invisible at 1080p (crop at 14s vs 20s). The viewer cannot verify the "find", so the tension never lands. | high | Same as above — without this the video has no readable game. |
| ~17s | Pointer dot sits exactly on the odd tile (the click) — the one clear "found it" moment. | — (positive) | — |
| ~26–33.6s | Ending holds on an empty board with "PLAY AGAIN". The demo's result line ("All five rounds cleared. Average …") is never visible (below the fold / behind the caption). Caption promises "Five rounds. Real times." but only the HUD's "Last 3.23s" is on screen. | medium | Keep the result line in frame, or put the average in the caption. |
| ~31.9–33.6s | Narration ends at 31.881s; final 1.7s is a silent hold on the same caption. | low | Trim or extend narration. |
| whole | Narration only, no music/SFX; long silent gaps. 12 captions for 5 rounds ("Found it." / "Still there." repeat). | low | Tighten. |
| whole | Captions readable at 1080p. | — (positive) | — |

**Most material weakness:** the 144-tile grid and the shade difference are not legible at
1080p — the video's whole premise is invisible, so the "find" cannot be experienced.

---

## 3. search_bar.mp4 — "The Polite Search Bar" (29.0s, 7 captions)

**Verdict: watchable.** Best structure and payoff of the three; one framing error at the climax.

| timestamp | finding | severity | suggested fix |
|---|---|---|---|
| 0.0–2.5s | Static but the UI is readable (search bar, suggestion chips, judgment log). Caption "A search bar with standards." Premise is clear enough from the interface. Top ~300px is empty black. | low | Fill or crop the top; not blocking. |
| ~5s | Rude query "find me a job" → "I do not answer that." + log entry "refused · exchange 1". Caption "Rude: refused." Clear cause and effect. Pointer dot covers "SEARCH" → "SE●CH". | medium | Pointer fix. |
| ~8–11s | Polite query → "3 results, all fictional." with three job cards. Caption "Polite: three fictional results." Good payoff beat. | — (positive) | — |
| ~14–17s | "please find me a job on a boat" → "0 boats. 12 jobs mention 'sailing'." Caption "Still polite. Still strange." Strongest comedic beat; reply text fully readable. | — (positive) | — |
| ~20–26s | "please make it a job about meetings" → "You already have 58 meetings." + invite card "Re: your search history". Caption "It knows about the meetings." / "Then it sends you an invite." Genuine payoff and a good cross-video callback. | — (positive) | — |
| ~26.5–28.5s | The single camera move (metadata: 1 camera region) pushes in and **crops the left third**: title becomes "te Search Bar", reply title becomes "ady have 58 meetings.", chips and reply body cut off. Important content is unreadable for ~2s, during the payoff. | high | Reframe the move so the reply stays in frame, or cut the move. |
| ~28.0–29.0s | Narration ends at 28.026s; final ~1s is silent. | low | Trim. |
| ~28.9s | Frame returns to full; ends on the disclaimer caption "Fictional. Local. Nothing leaves the page." Clean, but it closes on a disclaimer instead of the invite punchline. | low | End on the invite, move the disclaimer earlier. |
| whole | Narration only, no music/SFX; silent gaps between lines. | low | Music bed / tighter gaps. |
| whole | Captions readable at 1080p. | — (positive) | — |

**Most material weakness:** the one camera push-in crops the left third during the climax,
making the payoff reply unreadable for ~2s.

---

## Cross-video ranking

1. **search_bar** — cleanest cause/effect, strongest comedic payoff, best caption-to-visual match. Penalised only by the end camera crop.
2. **meeting_multiplier** — best single visual (the calendar becoming a wall) and good escalation, but a dead 3.5s open, persistent pointer artefacts and an unvoiced final line.
3. **colour_outlier** — the premise is illegible; the game cannot be read, so the video does not communicate its own joke.

Single most material weakness each:
- **meeting_multiplier:** static, caption-only opening (first 3.5s) with the title/counter cropped off.
- **colour_outlier:** the 144-tile grid and the shade difference are invisible at 1080p.
- **search_bar:** the final camera push-in crops the reply during the payoff.

---

## Corrections, ordered by impact

1. **Fix the pointer artefact (all three videos).** A lime/white circular pointer lands on
   button labels and sits there, obscuring "SEND EMAIL", "SEND AGAIN", "THE CALENDAR IS FULL",
   "PLAYING" and "SEARCH". This is the cheapest, highest-impact repair: hide the pointer when
   idle and never render it over label text.
2. **Make colour_outlier's board legible.** Add tile gaps/borders and raise the lightness
   difference (or enlarge the board) so 144 tiles and the odd tile are actually visible at
   1080p. Without this the video has no readable premise.
3. **Fix the capture framing.** meeting_multiplier and colour_outlier are both captured
   scrolled/clipped: the page title is off-frame and the demo's own result line is hidden.
   Capture the page unscrolled and keep the result line visible.
4. **Re-do search_bar's final camera move** so it does not crop the left third during the
   invite payoff (or remove the move).
5. **Repair the endings' audio.** meeting_multiplier's last caption plays over 2.8s of
   silence; colour_outlier and search_bar have 1–1.7s silent tails. Narrate the final line or
   trim the tail.
6. **Give meeting_multiplier motion in the first 3.5s** (slow push-in on the calendar, or
   open on the click) and consider a push-in as the calendar fills.
7. **Reduce the overlapping event text** at meeting_multiplier's wall stage so density reads
   as a wall rather than double-printed noise.
8. **Optional: add a music bed** or tighten the 1.7–3.3s silent gaps; all three are narration
   only with dead air between lines.

---

## Round 2 — after corrections

**Modality (read this first).** This is a **3-frame re-check, not full playback**: one frame per
video, extracted with `ffmpeg` at a single timestamp each (`meeting_multiplier` @ 24s,
`colour_outlier` @ 30s, `search_bar` @ 24s), read as images from `/tmp/m023-r2/`. I did **not**
re-watch the videos, did not re-probe audio/streams, and did **not** collect any audience
feedback, engagement data or A/B results. Nothing below is a claim about viewer response, and
timestamps other than the three sampled are carried over from Round 1 unverified. A frame at one
timestamp cannot confirm a fix that only applies at another moment.

Frames reviewed: `meeting_multiplier` @ 24s, `colour_outlier` @ 30s, `search_bar` @ 24s.

### Finding-by-finding status

| Previous finding | Status | Evidence |
|---|---|---|
| **m1.** Lime pointer is a filled dot that covers button/UI labels ("SEND ●GAIN", "THE CA●NDAR IS FULL") | **improved** (shape fixed, placement not) | 3-frame check. `meeting_multiplier` @24s and `search_bar` @24s: pointer is now a **hollow ring**, but the ring still lands on label text — `search_bar` reads "SE◯RCH"; `meeting_multiplier`'s final label reads "NDAR IS FULL" with the ring on a letter. Shape corrected; occlusion of labels remains. |
| **m2.** Pointer sits in empty space when idle | **remaining** (unverifiable) | 3-frame check. `colour_outlier` @30s shows the ring parked on a board tile, not empty space — but a single frame cannot show idle behaviour at other times. |
| **m3.** Page header/title + counter off-frame (scrolled capture) | **remaining** | 3-frame check. `meeting_multiplier` @24s: top strip still black, no title/counter. `colour_outlier` @30s: title still clipped — only "04 tiles. One is a slightly different shade…" visible at the top edge. |
| **m4.** Static, caption-only opening (first 3.5s) | **improved (claimed)** | 3-frame check cannot verify an opening. Claimed shortening is plausible but unconfirmed here. |
| **m5.** Silent tail under the closing caption | **improved (claimed)** | 3-frame check cannot verify audio. Claimed shortening unconfirmed here. |
| **m6.** Wall stage: overlapping event text reads as double-printed noise | **remaining** | 3-frame check. `meeting_multiplier` @24s still shows stacked cards with two labels printed over each other ("Follow-up sync/Bob" over "Align on sync/Alice", "Re: quick sync/You" over "Re: pre-sync/Charlie"). |
| **m7.** Final state label unreadable (pointer covers "LE") | **remaining** | 3-frame check. `meeting_multiplier` @24s: final label card is clipped by the left frame edge and the ring sits on it — "NDAR IS FULL". |
| **m8.** colour_outlier board is a flat field; 144 tiles not visible | **remaining** | 3-frame check. `colour_outlier` @30s: board still renders as one flat grey field with **no tile gaps or borders**; I cannot count 64 tiles in the frame. The odd tile is now faintly visible as a lighter square, but the grid itself is still not legible. |
| **m9.** Odd tile invisible in rounds 4–5 | **improved** | 3-frame check. `colour_outlier` @30s (Round 5/5): a lighter tile is visible mid-board with the ring on it. Faint, but present. |
| **m10.** HUD outside/overlapping the board | **fixed** | 3-frame check. `colour_outlier` @30s: "Round 5/5 · Misses 0 · Last 3.24s" sits **inside** the board's top-left. |
| **m11.** Board too small (~36% of frame width), large black margins | **remaining** | 3-frame check. `colour_outlier` @30s: board still ~730px of 1920 (~38% width), wide black margins left/right. |
| **m12.** search_bar final push-in crops the left third during the payoff | **fixed** | 3-frame check. `search_bar` @24s: full frame, title "The Polite Search Bar" complete, reply "You already have 58 meetings…" fully readable, invite card in frame. No crop. |
| **m13.** search_bar ends on the disclaimer instead of the invite | **remaining** | 3-frame check @24s is pre-end; not verifiable here. |
| **m14.** Silent tails on colour_outlier / search_bar | **improved (claimed)** | 3-frame check cannot verify audio. Unconfirmed here. |
| **m15.** Captions readable at 1080p | **fixed / holding** | 3-frame check. All three frames: captions large, white with black outline, legible. |

### New material defects visible in the 3 frames

1. **`meeting_multiplier` @24s — final label clipped by the left frame edge.** The "THE CALENDAR
   IS FULL" card is cut off at the left of the frame (reads "NDAR IS FULL"), and the pointer ring
   sits on the surviving text. This lands at the exact payoff moment. (Related to m3/m7.)
2. **`colour_outlier` @30s — 64 tiles still not demonstrated.** The board is a flat grey field;
   the odd tile is visible but the grid is not. The premise ("8x8, one different") still cannot be
   counted or verified from the frame. (Related to m8.)

No other new defect is visible in these three frames.

### Verdict per video

| Video | Verdict | Publication-candidate? | Single remaining weakness |
|---|---|---|---|
| **meeting_multiplier** | **watchable** | **Still engineering footage** — needs one more pointer/framing pass before publishing | The pointer ring and the left-edge clip still obscure the final "CALENDAR IS FULL" label at the payoff. |
| **colour_outlier** | **watchable** (improved from weak) | **Still engineering footage** — premise legibility not yet proven | The board still reads as a flat field; the 8x8 grid is not legible, so "one different shade" is not demonstrable. |
| **search_bar** | **strong** | **Publication-candidate** | The hollow pointer ring still sits on the "SEARCH" button label. |

**Cross-video note.** `search_bar` is the only one I would publish today. The two fixes that
actually landed (ring instead of dot; search_bar crop removed; colour_outlier HUD inside the board;
odd tile now visible) are real, but the **pointer-over-text** problem is not solved — the ring is
hollow now, yet it still parks on the label in all three frames. Re-hiding the pointer when idle,
or offsetting it off text, is still the cheapest remaining repair.

## Round 3 — implementer corrections (not independently reviewed)

After round 2 the implementer made three further corrections and re-rendered:

1. The injected pointer was **removed entirely**. The demonstrations' own press
   state is the feedback; a ring still landed on a label.
2. The colour grid gained a **1px gap** so the 64 tiles are countable without
   giving the odd tile away.
3. The meeting reveal region now starts at 24.0s, before the last escalation
   beat ends, so the payoff frame is not mid-transition.

The implementer inspected the final frames at 25s (meeting), 30s (colour) and
24s (search). These three corrections have **not** been re-checked by the
independent reviewer; they are recorded here as implementer evidence, not as an
independent verdict.
