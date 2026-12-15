# Independent creative critique — Mission 022

Reviewer: a separate agent that did not write either demo set. Method: read the
generated HTML source and the static before/after frames; no video existed, so
timecodes are inferred from each package's stated action script, not measured
from footage. The reviewer ran no HTML and captured no fresh frames.

## Sibling discovery set (15 candidates, 5 selected)

- **S-A Search Bar That Judges You — 7/10.** Payoff half-genuine: the politeness
  check and button state are real, but the promised payoff (“types 'Screw you',
  bar closes itself”) does not exist. The after-frame shows the polite path.
  The rude path prints one of five hardcoded insults. The button is never
  disabled, so “refuses to search” is false.
- **S-B Hidden 3D Model in CSS — 6/10.** Genuine `preserve-3d`, mouse-mapped
  rotation. But it is an open four-face box, not a cube; no top or bottom.
  Payoff is a realization, not a visible transformation.
- **S-C The Mouse That Reads Your Mind — 3/10 as built (concept 7/10).** Not
  demonstrable: `isRunning` is never set true, so `updateSpeed` returns early
  and the button never dodges. The highest-scoring candidate (94) is dead.
- **S-D Excel Chart That Eats Data — 5/10.** Payoff visible (blank grid, “ALL
  DATA CONSUMED”) but fake: bars are `Math.random()` heights unrelated to the
  cell values, and it is HTML, not Excel or VBA.
- **S-E PDF That Breathes — 6/10.** Genuine CSS, honest. Payoff is a 5% scale
  pulse — too subtle to read on camera — and the “PDF” is three all-caps lines
  in a bordered div.

## This session's set (first pass)

- **P-A Meeting Multiplier — 8/10.** Payoff genuine and legible: recursive
  nested cards, counter climbing. But it contradicts its own “moment that
  matters”: `grid.innerHTML = ''` on every SEND wipes the grid, so it never
  “fills by itself”; the counter only moves on press.
- **P-B The Keys You Thought You Pressed — 4/10.** Payoff fabricated: misses
  come from `Math.random() > 0.1`, not from the creator's real keystrokes, and
  the “intended” row is the target sentence, so it never shows what was actually
  pressed. The central claim is a random number.
- **P-C The Colour That Should Not Exist — 7/10.** Genuine play, distinct
  mechanism. But the promised reveal is unreachable: `endGame` is only ever
  called with `false`, and the win branch's reveal is a no-op. There is no win
  path and no odd-tile highlight.
- **P-D How Many Browser Tabs Can You Actually Search? — 5/10.** Honest intent,
  broken measurement: `startTime` is never set, so `timeTaken` is
  `Date.now()/1000` and the graph is garbage. The target tab is also
  pre-highlighted and auto-scrolled into view, so the search is trivial.
- **P-E The Run-On Sentence Surgeon — 5/10.** Transformation is real but the
  “live cut counter” is dead: the source text has no `.` or `!`, so `cutCount`
  stays 0; spaces insert `<br><br>`, breaking the wall at every word, not into
  sentences.

## Verdicts

- **Strongest recommendation: P-A, the Meeting Multiplier.** The only concept
  whose result is inherently camera-worthy, universally understood without
  narration, genuinely computed, and distinct from all others. Its defect is one
  line, not the idea.
- **Duplicates in mechanism despite different nouns:** S-D and S-E (static
  document/grid animates); P-A and P-E (press button, watch text/cards multiply
  or reflow behind a counter); P-B and S-A (type text, get a judgment/diff).
- **Reject as boring, generic, or not honestly demonstrable:** S-C (broken
  build), S-D (fake bars), P-B (fabricated ghosts), P-D (broken timer, rigged
  target), P-E (dead counter). S-E and P-E are generic “satisfying
  transformation” with no real payoff.

## Action taken

The Workshop contract was strengthened with two rules — the result must be
computed from the creator's real input (never `Math.random()` standing in for a
measurement), and the visible result must be the described payoff, reachable and
observable — and the five demos were regenerated. The first-pass defects are
kept in `evidence/packages/first-pass/`.
