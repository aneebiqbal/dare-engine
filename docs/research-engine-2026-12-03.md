# Research engine and product pass: 2026-12-03

This is what was wrong, what changed, what was measured, and what is still open. It is the evidence for branch `feat/production-board-fast-research`.

## 1. What the owner saw

- Runs took 15–30 minutes, never ended, or failed with no way to continue.
- Cancel did not stop a run.
- Scripts never arrived.
- The Mac looked connected but idle.

## 2. Root causes found in production data and on the Mac

| Symptom | Root cause (measured) | Fix |
|---|---|---|
| Runs saved 0 ideas | Schema-constrained decoding writes only *required* fields. The idea schema required neither a minimum count nor the hook. The model answered `{"candidates": []}` in 5 tokens, and later 12 of 12 concepts had no hook and failed the `too_short` gate. Outlines had no hook, so scripts failed "no hook". | Every field a gate reads is required. The device-facing schema now requires every property (`remote_inference.decode_schema`), while validation still uses the original schema. The idea list must have at least 2 items, and an empty answer is retried once. |
| Cached bad answers replayed | The inference cache key ignored the schema. | The key includes the device schema. |
| Cancel never stopped | Cancel only set a flag, which was checked at the next stage boundary (up to 10 minutes away). | Cancel takes effect at once (`_stop_now`): it fails the run's model and research jobs, finalizes a run that has no live executor, raises `RunCancelled` inside a model wait, and the device aborts generation on a 409. Measured stop: 11.9 s at a CPU stage, and within one poll during a model wait. |
| Queued runs became "interrupted" | Every API boot marked runs with a queued job as interrupted. | Recovery leaves queued runs alone. |
| No Continue option | Interrupted runs were in neither the active list nor recent work, and resume refused a run that had no checkpoint. | Recent work offers Resume, Retry, Continue or Restart, and resuming a run with no checkpoint starts it from the beginning. |
| Scripts never came | "Write script" ran 4–5 device calls inside one HTTP request, so the proxy timed out. | Scripts are written in the background under a 6-minute deadline. A rewrite uses the complete writer and keeps creator edits. |
| Mac "idle" | (a) The worker LaunchAgent used a revoked token file and the wrong API origin. (b) **The Mac slept**: system sleep was set to 1 minute, it woke for about 45 s every 15 minutes, and the managed database dropped every connection while it slept. | (a) The LaunchAgent now uses the keychain token by reference; a backup of the old plist is in `~/.clipdesk/`. (b) The worker holds a `caffeinate -i -s` assertion for its own lifetime (`CLIPDESK_KEEP_AWAKE=0` opts out). |
| Device starved | An expired job was refused by the device, then re-queued, then claimed again, forever. Oldest-run-first ordering kept it at the head of the queue. | A failure after the deadline is terminal, claims skip expired jobs, and a sweep runs every minute. |
| Provider failures invisible | The pinned fetcher returned the *body* for any HTTP status, so a YouTube 429 read as "0 items, ok". | Status 400 and above raises `HTTPError`; failures are recorded per provider. |
| "Partially completed, 0 ideas" with no reason | Retrieval returned nothing because the YouTube daily quota was used up and GDELT refused the host. | The run reuses up to 14 days of the owner's stored evidence for the same subject, labelled as reused. Otherwise it fails at once with one sentence per source. |
| Slow stages | Evidence was stored with one INSERT per row (~250 ms each against the managed DB), and progress made four round trips. | Both are now single statements. Live-output posts are one autocommit UPDATE. |
| Run budget burned while waiting | Time a run's model calls spent queued behind other work counted against its budget. | Queued time is credited back, capped at 15 minutes, and the device-side deadline is kept in step. |

## 3. Measured end to end

The test ran on the owner's Mac against the shared database. It used an isolated research worker (`DEPLOYMENT_ID=owner-neon-e2e`), the production model routing (`qwen3.8:27b-mlx` for ideas, `qwen2.5-coder:14b` for scripts) and the paired LaunchAgent worker, with the Mac kept awake. The driver is `scripts/e2e_research_flow.py`.

**Run 1 (DaVinci Resolve, first research): `done` in 510 s.**

| Model call | Model | Tokens | Generation | First token | Job, incl. queue |
|---|---|---|---|---|---|
| ideas (`topic_candidates`) | 27B | 1715 | 70.7 s | 29.5 s | 84.4 s |
| fact plan | 14B | 444 | 24.8 s | 12.5 s | 35.8 s |
| outline | 14B | 467 | 20.2 s | 7.3 s | 32.2 s |
| narration 1 | 14B | 1119 | 41.9 s | 5.8 s | 55.0 s |
| narration 2 | 14B | 267 | 10.1 s | 4.3 s | 19.1 s |
| production package | 14B | 794 | 46.2 s | 7.3 s | 57.4 s |
| competing angles | 14B | 255 | 16.0 s | 6.3 s | 25.2 s |

- **First qualified idea:** 3 min 25 s after the click. Three concepts were rejected by the quality gates.
- **First complete script:** 8 min 30 s, 943 spoken words, 4 beats, a shot list, and claims validated.
- **Unsupported claim caught:** the claim validator flagged "cuts editing time in half" as UNSUPPORTED (a statistic the citation does not contain). The title gate now also rejects that pattern before a script is paid for.

**All four runs** (two topics, each researched and then researched again):

| Run | Topic | Status | Wall | Ideas saved | Complete scripts |
|---|---|---|---|---|---|
| 1 | DaVinci Resolve | done | 510 s | 1 | 1 (943 words) |
| 2 | Sustainable living | budget_exhausted | 639 s | 4 | 1 (624 words) |
| 3 | DaVinci Resolve, research again | budget_exhausted | 561 s | 2 | 1 (674 words) |
| 4 | Sustainable living, research again | done | 472 s | 1 | 1 (753 words) |

- **Totals:** 8 ideas, 4 complete scripts, median 536 s.
- **Research again** produced new concepts every time. Run 3 had none of run 1's titles.
- **Cancel test:** a live run stopped 16.8 s after Cancel, at the cluster stage.
- **Budget-exhausted runs** kept the ideas and the script they had finished. Their unfinished second script was marked failed with "only 71 s of the 600 s budget remained", and the creator can Continue it.
- **Off-topic test topic:** "Sustainable living" did not match the test channel's video-editing niche. The model kept to the channel's pillars, so those ideas are about editing on a budget.

**Targets:**
- First concept within 90 s: **missed** (3.4 min).
- First complete script within 5 min: **missed** (8.5 min).
- Pages under 1 s: **met** (all 24 QA page loads were 514–649 ms).

Where the time goes:
- Device generation: about 230 s at 12 tok/s on the 27B and 27 tok/s on the 14B.
- Pre-ideation stages: about 70 s.
- Gates and critique: about 50 s.

## 4. Still open (owner decisions or follow-ups)

1. **Deploy.**
   - The local API container still runs an earlier build. Restarting it applies the code and additive migration `0069` (channel context) to the shared database. That step was left for the owner.
   - The production VPS needs the same deploy.
2. **Speed beyond the hardware.**
   - The 5-minute script needs fewer or faster device calls. Options:
     - try `OLLAMA_NUM_PARALLEL=2` with a benchmark;
     - a faster creative model, with a quality comparison;
     - derive the package instead of calling the model for it (saves ~57 s);
     - skip competing angles in the first run (saves ~25 s).
3. **Provider keys.**
   - Tavily, Exa and Firecrawl are integrated but have no keys yet, and none was called live.
   - The YouTube quota resets at midnight Pacific.
   - Keys are encrypted with the deploying instance's `SESSION_SECRET`, so a local stack cannot decrypt production's keys.
4. **Neon** dropped TLS connections while the Mac slept. Pooled connections now use TCP keepalives, and single-statement reads retry once.
