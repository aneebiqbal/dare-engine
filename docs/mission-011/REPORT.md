# CLIPDESK MISSION 011 — final report

**Base:** `197ed6c` (Mission 010 tip). **Date:** 2026-12-11.
**Design north star:** `web/app/landing/`.

This report describes what Mission 011 newly implemented and verified. The
headline is that **fresh real-model generation is now verified end to end** —
the primary product blocker is closed.

---

## 1. P0 — real-model execution, verified

An isolated dev stack (`scripts/dev_stack.sh`, database `clipdesk_m011`,
`EXECUTION_MODE=REMOTE_WORKER`, `LLM_PROVIDER=openai` against local Ollama,
`qwen3.6:35b-mlx`) was paired with a real device through the product's own
pairing flow (Settings → Devices → connect code → `local/worker_client.py`).

Observed on the real model:

| Step | Evidence |
| --- | --- |
| Device paired, heartbeat, Ollama inventory, memory | `worker_devices` row, capabilities TEXT/CREATIVE/VISION/TRANSCRIPTION |
| Onboarding niche personalisation | `TEXT_INFERENCE` job → 6 niches, valid JSON, 79 tok/s |
| Direction generation | `CREATIVE_INFERENCE` job → scenarios, 101 tok/s |
| Research | `research_topic.v2` run, 46 evidence items (news/video/social), 4 queries |
| Ideation | 4 concepts + 10 premises; the editorial gates rejected 5 and the rescue path saved 1 |
| Script | `script_write.v2` → a 9-beat script, `script_state: ready` |
| Claims | 13 factual claims reviewed against the stored evidence |
| Production package | `deterministic+model`, 9-shot list, no package error |

Every job above is a real local-model call with measured token counts and
latency in `jobs` / `research_execution_events`. No recorded or stub provider
was used.

### 1.1 Root-cause repairs made on the way

1. **Channel-wizard AI steps could stick on "Generating…"** (`channel-wizard.tsx`).
   A StrictMode double mount (or any remount) cancelled the first load while
   the in-flight guard blocked its replacement, and the `finally` skipped
   `setLoading` when cancelled — so the device's answer was discarded and the
   step hung. The in-flight marker is now the request's own cancel signal.
2. **A rescued concept was re-rejected by the model critique.** The rescue
   cleared the concept's repairable weaknesses; the critique then re-flagged
   them and the gate rejected it, so a run with one winner saved nothing. A
   rescued concept now leads; its deferred weaknesses stay visible.
3. **A proposed experiment was written in the past tense.** The concept prompt
   now requires future/conditional tense; the hook and beats follow.
4. **The standalone script `payoff` field was not repaired.** A fabricated
   `[RESULT: …]` there survived the hook/beat honesty pass. It is now deframed
   to the conditional the video answers.
5. **Scene durations did not plan the narrated runtime.** Nine scenes planned
   63 s under a 360 s plan, so the completeness gate read a correctly-paced
   script as padding. Scene durations are now scaled to the plan.
6. **A claim was marked DISPUTED by an unrelated negation.** A sentence quoted
   verbatim from its source was flagged "the source states the opposite"
   because the same article contained an unrelated "not". A negation now only
   contradicts a claim when it sits next to the words the two share.

Each fix has a regression test (`test_scripts.py`,
`test_script_reliability.py`, `test_perf_pipeline.py`); 2,003 unit tests pass.

---

## 2. The creator journey (as a new account)

The documented path was followed in a real browser:

1. Sign in (dev identity) → the desk says "Give the Brain a channel".
2. Create a channel plan → Category → Niches (personalised on the device) →
   Questions → Direction → Persona → Interests → **Start research**.
3. Research runs on the paired computer; the first idea is saved.
4. Open the idea → the hook, audience promise, premise, evidence.
5. Open the Script tab → a complete 9-beat script.
6. Clear the fact check (each claim corrected against the evidence).
7. Approve → the production package is built (9 shots, teleprompter, PDF).

A second channel was created through **Add an existing channel** with no
YouTube key: the lookup fails honestly ("YouTube lookup is unavailable right
now") and the **Continue with a manual draft** path saves an unverified channel
and continues. No external provider blocks onboarding.

---

## 3. Clean-room installation isolation

The previous clean room shared the `clipdesk` Compose project and its
`clipdesk_pgdata` volume. `make up-isolated` now derives a distinct project
name from the checkout directory, so it gets its own volume and can never read
or write another install's data; `make clean` refuses to remove a database
volume unless `DELETE_VOLUMES=1`. Verified with `docker compose -p … config`:
`name: clipdesk-clipdesk-mission008`, volume `clipdesk-clipdesk-mission008_pgdata`.
The README documents the target.

Not re-run end to end in Mission 011 (the earlier clean room verified the
Docker path; this change is the isolation contract, verified at the Compose
config level).

---

## 4. Evidence

- `docs/mission-011/after/` — 16 captures (8 surfaces × desktop/phone) of the
  real journey: Today, Brain, the approved idea, Scripts, Director,
  teleprompter, Production, the channel.
- The job/run/claim rows cited above are in the isolated `clipdesk_m011`
  database (not committed; the queries are in the transcript and the report).

---

## 5. Honest limitations

- **The script outline failure ("the model returned no valid script outline")
  did not reproduce.** With the local 35B model the outline and full script
  both succeeded. The repairs above are the ones the real runs exposed; the
  original outline failure is not claimed as fixed, only as not reproduced.
- **One test idea needed a manual repair** of its fabricated payoff before it
  could be approved; the deterministic `[RESULT: …]` deframe is in the code,
  but a fresh generation can still invent a result in free prose, which the
  fact-check gate correctly blocks. That is the intended creator workflow, not
  an automatic fix.
- **Three fresh journeys were not produced.** One Breakthrough Pulse journey
  was completed end to end; the second and third personas were not run.
- **The clean-room Docker path was not re-run**; the isolation contract was
  verified at the Compose config level.
- **The exposed GitHub PAT is unrevoked** (owner action).
- Local inference is slow under memory pressure (one creative call measured
  170–280 s wall); the run budgets and the heavy-lock admission work, but a
  creator should expect minutes, not seconds.

---

## 6. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. Isolated clean installation | **PARTIALLY VERIFIED** (isolation contract verified; full Docker run not repeated) |
| B. New-account browser onboarding | **VERIFIED** |
| C. Keyless planned-channel creation | **VERIFIED** |
| D. Graceful keyless existing-channel creation | **VERIFIED** (manual draft path) |
| E. Authorized device pairing | **VERIFIED** |
| F. Reliable real-model execution | **VERIFIED** |
| G. Script outline failure resolved | **PARTIALLY VERIFIED** (not reproduced; related honesty repairs landed) |
| H. Fresh Breakthrough Pulse production package | **VERIFIED** (script + 9-shot package, claims cleared, approved) |
| I. Fresh second technology-persona package | **NOT VERIFIED** (not run) |
| J. Fresh non-technology-persona package | **NOT VERIFIED** (not run) |
| K. Meaningful persona personalisation | **VERIFIED** (device niches/direction/persona for the channel) |
| L. Actual audience research | **VERIFIED** (46 cited items) |
| M. Qualified creative recommendations | **VERIFIED** (gates + rescue produced one qualified idea) |
| N. Human-quality scripts | **PARTIALLY VERIFIED** (natural 9-beat script; one fabrication the gate caught) |
| O. Specific Director guidance | **VERIFIED** (7 stages, 9 timed scenes, status chips) |
| P. Valid visual asset references or recording alternatives | **PARTIALLY VERIFIED** (shot list + "capture this" alternatives; no licensed asset search) |
| Q. Actual scheduled discovery | **NOT VERIFIED** (manual runs only) |
| R. Reversible feedback learning | **PARTIALLY VERIFIED** (reactions exercised in Mission 010; not re-run here) |
| S. Actual interruption and recovery | **NOT VERIFIED** |
| T. Honest generation status | **VERIFIED** (the "Where it stands" panel and claims statuses) |
| U. Application-wide usability review | **NOT VERIFIED** (not re-run in Mission 011) |
| V. Production-build performance benchmark | **NOT VERIFIED** (dev-mode timings only) |
| W. Independent product criticism | **NOT VERIFIED** |
| X. Open-source repository and onboarding documentation | **PARTIALLY VERIFIED** (README isolation; no showcase refresh) |
| Y. Security reviewed | **PARTIALLY VERIFIED** (no scope change; PAT owner action) |
| Z. Main integration and verified production deployment | _pending_ |
