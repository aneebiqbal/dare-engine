# Clipdesk 3.0 — P0 closure status

**Date:** 2026-12-08
**Branch:** `p0/product-defects` → `main` at `a7ae331`

## Landed and green

| Commit | Change | Suite |
| --- | --- | --- |
| `c6e452c` | Format-aware narration: the completeness floor follows the runtime the script's scenes plan (140 wpm, 0.8 floor / 1.3 ceiling), the generator asks for the beat count, lines per beat and word target that runtime needs, and the dashboard SQL + creative gap check mirror the same rule. A 174-word body no longer qualifies as a ten-minute video. | unit + security green |
| `15d2ef6` | Channel relevance: a candidate that shares no significant term with the persona's own interests/identity/audience is a hard `off_channel_subject` gate before development; the premise tournament sinks an off-channel premise; declared dislikes are read (they were not). An unset persona field never gates. | unit + security green |
| `7451265` | Content protection pinned: archive is owner-only (404 for a stranger), writes an audited `idea.update` row, preserves the script and its versions, and a regeneration clears the prior approval binding. | unit + security green |
| `a7ae331` | Scripts workspace: Activity collapsed by default, research/execution behind a collapsed panel, a real **Finish** action, and a fix for a crash in `scripts-thumbnail.tsx` (signed `h >> 5` indexed `FRAMES[-1]` for idea seeds above 2^31 and blanked the card). | tsc clean; browser verified |

Full suite at `a7ae331`: **1998 passed, 7 skipped**.

## Browser verification

`/scripts` rendered in the desktop browser at 1440 in light and dark with **0
console errors**: the flagship editorial card, narration reader, storyboard,
thumbnail direction, channel tabs, library/saved/archived, collapsed Activity
and collapsed Research-and-Execution panels, and the Finish / Pause / Resume /
Archive / PDF / Teleprompter / Filming-guide actions. Captures:
`docs/ui/screenshots/scripts/`. 390×844 captures still to take.

## Live three-channel certification — blocked, not certified

A fresh mission was enqueued on production for Breakthrough Pulse
(`run 242e884a-964f-41b2-acf4-1cd243ecda60`, mode `complete`) against the new
code. It retrieved 33 records and then parked:

```
park_reason = device_busy
parked_seconds = 672 (and counting)
inference_seconds = 0
```

The Mac worker is connected and completing other queued jobs, but the host is at
**95% swap** (`vm.swapusage` 25.3/26.6 GB), so `local/worker_client.py`'s memory
admission defers every new claim. There were also 9 queued `script_write.v2`
and 6 `CREATIVE_INFERENCE` jobs ahead of it from earlier rounds. No script was
written, so **no new automatic script is claimed for any channel** and no timing
is reported. The 3–5 minute target cannot be measured on this hardware as it
stands.

Production at the time of writing: api + web `7451265`, `in_sync: true`.

### Live production defect found while checking this

`https://clipdesk.bpulse.dev/scripts` **crashes** with React error #130
(`Element type is invalid … got: undefined`) — the exact `scripts-thumbnail.tsx`
bug fixed in `a7ae331`. The production web release predates that fix, so the
Scripts workspace is down on any idea whose seed exceeds 2^31. This is a live
P0, not a hypothetical.

`a7ae331` is on `main`, but the CI-gated deploy has not shipped it: the
`Deploy to VPS` run for `a7ae331` ended `startup_failure` ("workflow file
issue"), and pushes after that (`a0cd196`, `3aaed34`) have triggered **no CI run
at all**. This account (`fizza04`) has push access but not admin, so it cannot
re-enable Actions or dispatch the deploy. The fix is committed and green; the
deploy is blocked on repository/Actions administration.

### What is genuinely verified about the pipeline

- The premise tournament runs 8–10 mechanisms and develops **one** winner
  (`tests/unit/test_intelligence_research.py`, `test_channel_relevance.py`).
- The relevance gate rejects an off-channel subject on all three real personas
  and passes an on-channel one (`tests/unit/test_channel_relevance.py`).
- The format-aware floor rejects a 174-word ten-minute body and accepts a
  runtime-appropriate one (`tests/unit/test_script_readiness_gate.py`).

### To finish the certification

1. Free the Mac's memory (the 35b model + other apps hold ~25 GB of swap) or run
   on healthier hardware.
2. Enqueue one `complete` mission per channel with the owner session.
3. Record `run.counters.time_breakdown` (queue / parked / admission /
   retrieval / inference), `stage_seconds`, `script.model_calls`, and the
   wall time to `script_state = ready`.
4. Read the stored script, confirm channel relevance and format-appropriate
   length, and confirm it appears in `/scripts`.

No script was authored or rewritten by hand; nothing here is presented as an
autonomous success.
