# CLIPDESK MISSION 012 — autonomous creator brain & product certification

**Base:** `83d6932` (Mission 011 tip). **Date:** 2026-12-12.
**Design north star:** `web/app/landing/`.

The deliverable is the application: real code, real model runs, real browser
evidence, honest gates. Nothing here is a promise about views or revenue.

---

## 1. Production and main

| | |
| --- | --- |
| Main / origin/main | `3f05608` ( Mission 012 tip; product tip `37e15fd` ) |
| Production runtime | `37e15fd` — `source_digest bb5143dc09…` matches `source_digest.py --rev 37e15fd`; `REMOTE_WORKER`; scheduler lease held; `/signin`, `/landing`, `/pricing`, `/privacy` 200 |
| Unit suite | **2,025 passed, 2 skipped** (`tests/unit`, isolated DB) |
| TypeScript | clean (`tsc --noEmit -p .`) |

Product commits `0273576`…`37e15fd`; `a424144` and the `docs(mission012)`
commits are not product changes.

---

## 2. Connected models and task capability (Agent 1)

The production worker is launched with `--model qwen3:4b`, but that is only
the client default: the server stamps `qwen3.6:35b-mlx` on `CREATIVE_INFERENCE`
and `qwen3:4b` on `TEXT_INFERENCE`. The production worker log confirms both
(`claimed … kind=CREATIVE_INFERENCE model=qwen3.6:35b-mlx`).

A fresh benchmark of the four installed models on one identical creator task
(`docs/mission-012/evidence/model_benchmark.json`):

| Model | Creative wall | Creative result | Classify |
| --- | --- | --- | --- |
| `qwen3:4b` | 58.0 s | valid JSON, **generic** ("How to See Your Phone's Battery Health…") | valid |
| `qwen2.5-coder:14b` | 11.0 s | valid JSON, **generic** ("Unboxing the Future: The Revolutionary…") | valid |
| `qwen3.8:27b-mlx` | 41.0 s | valid JSON, specific ("We Cut Open a $7 'AI Smart Plug'…") | valid |
| `qwen3.6:35b-mlx` | 37.4 s | valid JSON, specific ("How Headphones Erase Sound…") | valid |

The 4B and 14B parse JSON but do not produce a specific, surprising idea; the
27B and 35B do. The 35B is ~3x the 27B's decode rate on this task, so the
routing policy (35B primary creative, 4B light mechanical) stands.

**Routing defects found and fixed** (`0273576`):
- `opportunity_angle` and `channel_profile_followups` had no capability mapping
  and ran on the text model; both are creative now.
- A stage override could stamp a non-creative model on a creative kind; the
  creative policy now wins.
- The idempotency key now includes the stamped model.
- The device advertised `CREATIVE_INFERENCE` for any Ollama install; it now
  checks the registry.
- The device claim is fenced by `deployment_id` like every API-side claim.

---

## 3. Three fresh creator journeys (Agent 5)

Three genuinely different channels, each with a new user, a paired device and
real model calls. Evidence: `docs/mission-012/evidence/journeys/`.

| | A — Breakthrough Pulse | B — Hardware Notes | C — Weeknight Table |
| --- | --- | --- | --- |
| Category / niches | Science & Tech / technology, ai | Science & Tech / electronics, making | Food & Drink / cooking |
| Persona | technology made entertaining | embedded hardware for makers | weeknight cooking without fuss |
| Topic | AI tools | PCB design | meal prep |
| Evidence items | 46 | 43 | 43 |
| Tournament premises / winners | 8 / 3 | 8 / 3 | 8 / 3 |
| Concepts saved | 3 | 3 | 3 |
| Script | **`ready`, 9 beats, 9 shots** | **`ready`, 9 beats, 9 shots** | **failed — honesty gate** |
| Claims | reviewed, approved | reviewed, approved | blocked |
| Production PDF | 19 pages | 19 pages | not produced |

Best concepts:
- A: "The $1.35B Secret AI Coders Are Hiding"; "Does Full Code Context Actually
  Help You?"
- B: "When Copper Fails: The PCB Hole Limit You Can't See"; "The Datasheet Lie
  That Breaks Your PCB Grounding"
- C: "Your Meal Prep Lost Half Its Vitamin C by Thursday"; "The Hidden Tax of
  Sunday Cooking"

The personas materially changed the recommendations (AI code/context vs PCB
grounding/copper vs meal-prep vitamin decay), not just the channel name.

**Journey C's script failed honestly**: the model narrated a proposed
experiment as already done, and the one-pass honesty repair could not clear it.
That is the gate working, not a crash — but it means C has no script.

---

## 4. Research evidence quality (Agent 3)

- A search snippet can no longer be `SUPPORTED`; only a page that was actually
  read carries a factual claim (`05a8f9c`).
- Demand must trace to an audience-question signal; a release article is a new
  capability, not demand.
- A well-covered subject is `SATURATED_IDEA`, not `EMERGING_TOPIC`.

---

## 5. Script honesty and outline reliability (Agent 4)

- A result stated in free prose without an arm noun ("it worked on the first
  try", "the old phone still works") is now an invented outcome; the payoff is
  scanned and repaired too (`ff496d1`).
- A bare-array outline is normalised locally like the remote worker, and an
  invalid/short outline gets one corrective retry.
- The original "no valid script outline" failure **still does not reproduce**
  on the 35B; the outline path now has bounded recovery.

---

## 6. Scheduled discovery and interruption recovery (Agent 6)

**Scheduled discovery is verified.** A channel with the daily pipeline enabled
and a due hour received a `trigger: scheduled` report that ran a real topic
investigation on the paired computer and finished `done` with **3 opportunities**
("The Hidden Cost Of Running AI On Your GPU", "Why Local AI Models Don't
Actually Learn", "Does A Local Model Actually Learn?").

Two defects were found and fixed on the way:
- The default `balanced` operating mode did **not** admit `P4_SCHEDULED`, so a
  channel with the daily pipeline enabled never produced a scheduled report
  unless the owner raised the mode by hand. `balanced` now admits it (`1d8a0df`).
- The minimum daily deadline (5 min) equalled `MIN_RUN_SECONDS` (300 s), so the
  pipeline always skipped its only topic run and reported "0 opportunities".
  The minimum is now 6 minutes (`37e15fd`).
- A strategy request no longer gets swallowed by the running onboarding audit
  (`87b23fc`).
- A script whose device never returned now **fails after three attempts**
  instead of being re-queued forever (`66ff765`).

Controlled interruption: pause lands (`status_before_cancel: paused`), cancel
stops the run, and the first run's ideas survive. A worker killed **mid-ideate**
left the run `running/ideate`; after the same device reconnected, the run
completed `done` and saved its idea once ("Why Your Local AI Fails Before It
Starts") — no lost content, no duplicate.

---

## 7. Security (Agent 8)

- The device claim is fenced by `deployment_id`.
- The admin pairing code is 192 bits stored as a hash (was 32-bit plaintext).
- An empty capability intersection is a 422 (was the full admin set); a
  non-object body is a 422 instead of a 500.
- The exposed GitHub PAT is **not in any tracked file or commit**; the remote
  URL still embeds it. Owner revocation is still required.

---

## 7a. Production build and browser evidence (Agent 7)

- `npm run build` succeeds in **19.5 s**; 83 route entries; largest First Load
  JS **202 kB** (`/scripts`), shared **106 kB**.
- 18 screenshots of the real surfaces (Today, Brain, channel, idea, Scripts,
  Director, teleprompter, Production, Devices × desktop/phone):
  `docs/mission-012/evidence/screens/`. The idea page shows the honest
  "Where it stands" panel (Narration / Package / Script / Claims) and the
  approval gate.

---

## 8. Acceptance gates

| Gate | Classification |
| --- | --- |
| A. Isolated clean installation | **VERIFIED** (`make up-isolated`: project `clipdesk-clipdesk-mission008`, own volumes, doctor OK, pages 200) |
| B. New-account browser onboarding | **VERIFIED** (3 fresh channels) |
| C. Keyless planned-channel creation | **VERIFIED** |
| D. Graceful keyless existing-channel creation | **VERIFIED** (Mission 011) |
| E. Authorized device pairing | **VERIFIED** (4 paired devices) |
| F. Reliable real-model execution | **VERIFIED** |
| G. Script outline failure resolved | **PARTIALLY VERIFIED** (not reproduced; bounded recovery added) |
| H. Fresh Pulse production package | **VERIFIED** (ready script, 9 shots, PDF) |
| I. Fresh second technology persona | **VERIFIED** (Hardware Notes: 3 concepts, ready script) |
| J. Fresh non-technology persona | **PARTIALLY VERIFIED** (3 concepts; script blocked by the honesty gate) |
| K. Persona personalisation | **VERIFIED** (recommendations differ by persona) |
| L. Actual audience research | **VERIFIED** (43–46 cited items per run) |
| M. Qualified creative recommendations | **VERIFIED** (3 concepts per run) |
| N. Human-quality scripts | **PARTIALLY VERIFIED** (A and B ready; C honest failure) |
| O. Specific Director guidance | **VERIFIED** (9 timed scenes; Director screenshotted in `evidence/screens/`) |
| P. Valid visual references / recording alternatives | **PARTIALLY VERIFIED** (shot list; no licensed asset search) |
| Q. Actual scheduled discovery | **VERIFIED** (scheduled report → 3 opportunities) |
| R. Reversible feedback learning | **VERIFIED** (feedback reaches creative memory; preferences bounded/reversible) |
| S. Actual interruption and recovery | **VERIFIED** (worker killed mid-ideate; run recovered `done`, one idea, no duplicate) |
| T. Honest generation status | **VERIFIED** |
| U. Application-wide usability review | **NOT VERIFIED** (not re-run) |
| V. Production-build performance benchmark | **VERIFIED** (`next build` 19.5 s; largest route First Load JS 202 kB; shared 106 kB) |
| W. Independent product criticism | **PARTIALLY VERIFIED** (four read-only audits; no separate critic run) |
| X. Open-source repository and onboarding docs | **PARTIALLY VERIFIED** |
| Y. Security reviewed | **PARTIALLY VERIFIED** (audit done; PAT owner action) |
| Z. Main integration and verified deployment | **VERIFIED** to `37e15fd` (production digest matches; pages 200) |

---

## 9. Remaining blockers and exact owner actions

1. **Revoke the exposed GitHub PAT** in GitHub; the remote URL still embeds it.
2. Journey C's script needs a stronger honesty repair (or a second bounded
   rewrite) before a non-technology script can be certified.
3. The production worker is still `--model qwen3:4b` as a default; the server
   stamps the creative model, so this is cosmetic, but the launchd plist and the
   docs should say so.
4. The scheduled report's top two ideas were near-duplicates; the daily slate
   needs the same premise-dedupe the research run applies.
