# Model routing and critical-path benchmark: 2026-12-03

Raw numbers from the owner's Mac (Mac15,10, 36 GB, Ollama 0.40.19) for the
research pipeline's device calls, and what was changed because of them. The
driver is `scripts/bench_models.py`; every prompt is a real, finished job from
the `jobs` table (read-only), sent with the exact Ollama body the worker builds
(`worker_client._chat_body` plus the schema suffix `local_inference` appends),
at temperature 0, streamed, with first token measured at the client.

Device rules the driver enforces: it refuses to start while any
TEXT_INFERENCE / CREATIVE_INFERENCE job is queued or running, holds
`~/.clipdesk/heavy.lock` for its whole run (the worker cannot claim
underneath it), re-checks the queue every 4 s and closes the stream the
moment a real job appears, and sends at most three prompts per model per
section. One session was stopped mid-run by the guard (a queue check timed out
while Docker was restarting) and the next refused to start while Docker Desktop
was down; their completed rows are kept below. Real research jobs ran on the
device twice during the work; the driver waited for an empty queue each time.

## 1. Where a run's time went (baseline, before this change)

Run e8fe7bf2 (production routing: `qwen3.8:27b-mlx` ideas, `qwen2.5-coder:14b`
scripts), from `research_runs.counters.stage_seconds` and the `jobs` table:

| Stage | Seconds |
|---|---|
| plan / retrieve / demand / cluster / gap / qualify | 0.3 / 16.0 / 5.5 / 0.0 / 9.0 / 0.3 |
| ideate (context reads 2.9 + ideation job 66.6 + gating and bookkeeping 9.2) | 78.7 |
| gate | 1.9 |
| **first qualified idea** | **122.9** |
| script:0 (plan 44.0 + outline 34.9 + narration 59.1 + narration 25.9 job seconds, plus 7-8 s between calls) | 194.8 |
| **first complete script** (counter, from admission) | **322.1** |

The four other measured runs (c18113f0, 8b87acfd, 98b3c8f5, 014ee5e4) had the
same shape: first idea 117-205 s, first script 316-415 s.

Per model call, three kinds of time that are not generation:

| Job (run e8fe7bf2) | Job s (insert to done) | Ollama wall s | Not in Ollama | Model load s | First token s (device) |
|---|---|---|---|---|---|
| topic_candidates (27B) | 66.6 | 54.9 | 11.7 | 7.7 | 24.4 |
| evidence_plan (14B) | 44.0 | 29.0 | 15.0 | 4.3 | 14.8 |
| video_script outline (14B) | 34.9 | 23.4 | 11.5 | 0.0 | 7.5 |
| video_script_part 1 (14B) | 59.1 | 44.9 | 14.2 | 0.0 | 6.0 |
| video_script_part 2 (14B) | 25.9 | 13.1 | 12.8 | 0.0 | 5.2 |
| production_package_fill (14B) | 16.9 | 7.6 | 9.3 | 0.0 | 5.6 |

Between one job finishing and the next being inserted: 8.0 s, 7.1 s, 7.9 s.

Measured database cost from the API container (managed Postgres): one
autocommit statement 0.31 s; a pooled session (BEGIN, statement, COMMIT)
0.95 s. Per model call the cloud side paid, inline: a timeline event before the
enqueue (session), the enqueue (session), per poll a session plus a separate
cancel read (1.3 s, every 3 s), two timeline events when the job started, one
when it finished, and the usage row (session). The device side paid the claim
(control-plane auth plus claim, several round trips), a synchronous
"running on" progress call before starting Ollama (counted inside the
device's first-token figure), and the completion post. The device's
`first_token_ms` therefore overstates prompt evaluation: the same prompts
measured directly against Ollama below take 0.8-13 s, not 5-25 s.

## 2. Model residency (can the two models stay loaded?)

| Action | Context | Load s | Resident afterwards |
|---|---|---|---|
| load qwen3.8:27b-mlx | default (65,536) | 8.76 | 27B 18.2 GB |
| load qwen2.5-coder:14b | default (32,768) | 5.47 | 14B 15.3 GB only (27B evicted) |
| load qwen3.8:27b-mlx | 8,192 | 8.17 | 27B 18.2 GB |
| load qwen2.5-coder:14b | 8,192 | 4.84 | 14B 10.4 GB only (27B evicted) |
| reload qwen3.8:27b-mlx | 8,192 | 7.71 | 27B only |

They never co-reside on this machine, even with an 8k context (18.2 + 10.4 GB
exceeds what Ollama allows itself here). Every run therefore pays one 27B load
(7.7-10 s) and one 14B load (4.3-5.5 s); a longer keep-alive cannot help
because each run evicts the other model. What does help is doing the 27B load
while the run is still retrieving (section 6).

## 3. Prompt evaluation and the prompt cache

Prompt evaluation only (`num_predict` 1), 14B, script-stage prompts of run
e8fe7bf2, sent in production order:

| Probe | Prompt tokens | Prompt eval s | Effective tok/s |
|---|---|---|---|
| outline prompt (cold) | 1,206 | 4.85 | 249 |
| narration part 1 after the outline (different system prompt) | 730 | 2.88 | 253 |
| narration part 2 after part 1 (identical head up to "previous beat") | 817 | 1.12 | 732 |

Ollama reuses the KV cache of an identical prompt head: part 2 re-evaluated
only its new tail. Part 1 shared nothing with the outline (different system
prompt, different first line), so it paid for every token.

Restructured narration prompt (the outline's system prompt and leading block,
then the narration rules and the beat plan; `SCRIPT_SHARED_PREFIX=true`), run
right after the outline prompt, against the production narration prompt for
the same outline and the same three beats (14B, same session):

| Narration part 1 | Prompt tokens | Prompt eval s | Completion tokens | Gen s | Spoken words |
|---|---|---|---|---|---|
| production prompt | 730 | 4.78 | 1,128 | 78.75 | 795 |
| shared head with the outline | 1,379 | 4.56 | 819 | 55.88 | 525 |

The cache served part of the shared head (1,379 tokens in 4.56 s, where this
session evaluated 150-170 tok/s cold), but the longer prompt still took as long
as the production one (4.78 s), and the same beats came back 270 words shorter
(a short script costs a top-up call). **The shared prefix ships off** (`script_shared_prefix=False`);
part 2 already reuses part 1's head.

The 27B MLX runner (`qwen3.8:27b-mlx`) does not reuse a prompt head. Prompt
evaluation only, with a fresh first line so the first probe is cold:

| Probe (27B) | Prompt tokens | Prompt eval s | tok/s |
|---|---|---|---|
| ideation prompt, cold | 1,854 | 16.16 | 115 |
| head only (system prompt and creator lines) | 150 | 1.41 | 106 |
| ideation prompt right after the head | 1,854 | 15.10 | 123 |
| narration part 1 (27B, script section) | 738 | 5.65 | 131 |
| narration part 2 right after part 1 (identical head) | 826 | 6.33 | 131 |

On the 14B, part 2 after part 1 took 1.12 s for 817 tokens; on the 27B, 6.33 s
for 826. The difference after the warmed head (1.06 s) is inside the run-to-run
spread of this session, and part 2 shows no reuse at all. So the 27B warm-up
only loads the model; it does not send the prompt head.

## 4. The evidence plan

Production plan prompt (run e8fe7bf2) against the focused prompt the new
`intelligence.script_plan` sends (only the items a fact may come from: not a
video or social item, and with text to quote; ids mapped back afterwards), 14B:

| Probe | Prompt tokens | Prompt eval s | Completion tokens | Gen s | Wall s | Facts written |
|---|---|---|---|---|---|---|
| full pack (production) | 1,794 | 7.37 | 521 | 25.37 | 32.76 | 10 |
| usable sources only, run e8fe7bf2 (1 source) | 545 | 0.81 | 65 | 2.80 | 3.65 | 1 |
| usable sources only, run 8e19f022 (2 sources) | 696 | 2.29 | 8 | 0.28 | 2.59 | 0 |

In production the full-pack plan for e8fe7bf2 wrote 10 facts; 9 cited video
items and were dropped by rule, leaving the same single SUPPORTED fact the
focused prompt writes. Offline, over the 13 stored plan jobs of 2026-12-01..03
(each model fact re-validated with `scripts.validate_claims` against the same
evidence; verbatim facts from `scripts.verbatim_plan`):

| Run | Usable sources | Model plan: written / kept / status | Verbatim plan | Path now |
|---|---|---|---|---|
| c18113f0, e8fe7bf2, 8b87acfd, 98b3c8f5 | 1 | 10-14 / 1 / 1 SUPPORTED | 0 | focused model call |
| 014ee5e4 (x2) | 1 | 13-15 / 0 | 0 | focused model call |
| 60156908 | 2 | 8 / 6 / 3 SUPPORTED, 3 UNSUPPORTED | 2 SUPPORTED | focused call, merged |
| 8e19f022 (x2) | 2 | 14 / 8 / 6 SUPPORTED, 1 DISPUTED, 1 UNSUPPORTED | 2 SUPPORTED | focused call, merged |
| 4adbf106, 2aa4ac9b | 0 | 8 / 1 / 1 UNSUPPORTED | 0 | no call |
| fad5a8e1 | 0 | 10 / 3 / 3 UNSUPPORTED | 0 | no call |
| a6de0088 | 0 | 5 / 4 / 2 UNSUPPORTED, 2 PARTIAL | 0 | no call |

"Usable" excludes video/social items and bare links with no summary. Where
there was nothing usable, every fact the model wrote failed validation
("DaVinci Resolve 21.2.1 iPad includes a new feature that cuts editing time in
half", cited to a Reddit link with no text) and was still handed to the
outline as a "validated fact" with its failing status. The 8e19f022 model
"SUPPORTED" facts include statements such as "A news article titled '…' is
available"; the verbatim facts are the sources' own sentences ("Princeton
scientists have fused tens of thousands of living brain cells with
microscopic electronics…"). Quality gate for the change: every fact on the new
path still goes through `validate_claims`, video/social items are still never
a source, the script's claims are still checked by `claims.script_claims`
(unchanged), and `SCRIPT_PLAN_MODE=model` restores the old single call.

## 5. Model routing: ideation and script prompts on both models

**Machine state.** From about 12:20 UTC the Mac was under heavy memory
pressure from other work (swap 32.9 of 33.8 GB used, `kernel_task` 222 % CPU,
Spotlight 21 GB): generation fell to roughly half the production speed for both
models. Speeds below are therefore compared only within one session; the
production column is the same prompt's own job on the device earlier in the
day. One 27B row (8b87acfd, first session) overlapped a full unit-test run and
is excluded (prompt evaluation 18 tok/s).

Ideation (`topic_candidates`), identical stored prompts, same device schema.
Gate verdicts are from `scripts/bench_models.py rescore`, which re-ran
`intelligence.explain_quality` and `creative.merge_defects` (the deterministic
creative gates, `creative.explain_defects`) on every output with one version of
the gate code (the creative gates were being edited during the session, so
earlier verdicts were discarded):

| Run prompt | Model | Source | Prompt eval s | First token s | Completion tokens | tok/s | Wall s | Qualified / concepts | Defects |
|---|---|---|---|---|---|---|---|---|---|
| e8fe7bf2 | 27B | production job | – | 24.4 (device, incl. 7.7 load) | 1,434 | 40.3 | 54.9 | 0 / 3 | EVIDENCE_MISMATCH; GENERIC_TOPIC+UNVERIFIED_OUTCOME_CLAIM; GENERIC_TOPIC+GENERIC_TUTORIAL |
| c18113f0 | 27B | production job | – | 24.3 (incl. 7.4 load) | 1,243 | 33.4 | 57.4 | 0 / 3 | UNVERIFIED_OUTCOME_CLAIM; EVIDENCE_MISMATCH; IMPLAUSIBLE_PRODUCTION |
| 8b87acfd | 27B | production job | – | 22.4 (incl. 7.1 load) | 1,257 | 34.7 | 55.0 | 1 / 3 | –; EVIDENCE_MISMATCH; IMPLAUSIBLE_PRODUCTION |
| e8fe7bf2 | 27B | benchmark (session 2) | 18.28 | 28.48 (incl. 9.84 load) | 1,454 | 20.5 | 99.2 | 0 / 3 | EVIDENCE_MISMATCH; UNVERIFIED_OUTCOME_CLAIM; GENERIC_TOPIC+LISTICLE (and one generic_packaging) |
| c18113f0 | 27B | benchmark (session 2) | 23.17 | 23.55 | 854 | 15.8 | 77.2 | 1 / 2 | –; EVIDENCE_MISMATCH |
| 8b87acfd | 27B | benchmark (session 2) | 21.80 | 22.46 | 1,346 | 17.2 | 99.8 | 3 / 3 | – |
| e8fe7bf2 | 14B | benchmark (session 2) | 3.44 | 5.86 | 879 | 14.0 | 68.8 | 2 / 3 | –; IMPLAUSIBLE_PRODUCTION; – |
| c18113f0 | 14B | benchmark (session 2) | 0.09 (cached) | 2.88 | 813 | 14.5 | 59.2 | 1 / 3 | –; IMPLAUSIBLE_PRODUCTION; GENERIC_TOPIC |
| 8b87acfd | 14B | benchmark (session 2) | 4.08 | 4.80 | 917 | 15.2 | 65.0 | 2 / 3 | –; –; – (one near_duplicate) |

Session 1 (earlier the same day) 27B rows for e8fe7bf2 and c18113f0: prompt
evaluation 12.70 s and 13.25 s (145 and 158 tok/s), 29.4 and 20.2 tok/s,
1,451 and 1,260 completion tokens, wall 62.0 and 75.7 s; the 14B session-1
rows (same three prompts) produced the same token counts as session 2
(879 / 813 / 917) at 12.5-13.7 tok/s.

Totals with one gate version: 14B 5 of 9 concepts qualified (3 prompts, every
prompt produced at least one); 27B 4 of 8 in the matched session and 1 of 9 in
its own production outputs for the same prompts (5 of 17). In the matched
session the 14B was faster on every prompt (59-69 s against 77-100 s, the 27B
also paying a 9.8 s swap-in), and it writes ~880 tokens per reply against
~1,250-1,450 (shorter concept fields).

**Routing decision: unchanged, with a recommendation.** On these three
prompts the 14B shows an equal-or-better gate pass rate at lower latency, which
is the bar set for a change. The sample is three prompts, the speed figures
come from a machine under memory pressure, and the ideation model is not a code
default: it is the deployment's `CREATIVE_MODEL` setting (the code default is
empty, which already routes to the script model), which this change does not
touch. Recommended next step for the owner: run a 10-prompt A/B on a quiet
machine with `scripts/bench_models.py run --sections ideation` and, if the 14B
holds, set `CREATIVE_MODEL=qwen2.5-coder:14b`; that also removes the 27B/14B
swap (sections 2 and 7: about 8-12 s per run on top of this branch).

Script prompts of run e8fe7bf2 (outline, narration part 1, part 2) on both
models, same session conditions as above:

| Call | Model | Prompt eval s | Completion tokens | tok/s | Wall s | Result |
|---|---|---|---|---|---|---|
| outline | 27B | 10.18 | 751 | 31.1 | 34.4 | valid, 6 beats, hook |
| narration part 1 | 27B | 5.65 | 812 | 18.3 | 50.2 | valid, 515 words |
| narration part 2 | 27B | 6.33 | 472 | 15.3 | 37.3 | valid, 324 words |
| outline | 14B | 7.12 | 531 | 14.0 | 45.3 | valid, 4 beats, hook |
| narration part 1 | 14B | 4.78 | 1,128 | 14.3 | 83.7 | valid, 795 words |
| narration part 2 | 14B | 1.64 (head cached) | 347 | 15.0 | 24.9 | valid, 244 words |

Both produce complete, valid scripts (27B 839 spoken words, 14B 1,039). The 27B
follows the six-beat outline instruction where the 14B wrote four; the 14B
writes more narration per call. Neither is a clear win for the script stage,
which stays on the 14B (it is resident after ideation, and on the 14B the
narration part 2 head is served from the prompt cache).

Two concurrent lightweight 14B requests (the two stored
`production_package_fill` prompts) against the same two in a row:

| | Wall s | Completion tokens | First token s | tok/s |
|---|---|---|---|---|
| serial A then B | 26.97 | 284 | 4.33 / 3.77 | 15.2 / 14.9 |
| concurrent A and B | 19.59 | 284 | 11.33 / 0.18 | 15.1 / 15.0 |

Ollama ran them one after the other: A's first token came only after B had
finished (11.33 s), and generation speed did not change. The concurrent pair was
also helped by its prompts being cached from the serial pair (prompt eval 0.08 s
and 0.10 s instead of 4.19 s and 3.58 s), which accounts for the whole
difference in wall time. No throughput is gained from two requests at once on
this server configuration, so **one heavy slot stays the default**.

## 6. What changed (this branch)

Cloud (`api/app`), takes effect when the API and research worker restart:

1. **Evidence plan without the whole pack** (`intelligence.script_plan`,
   `scripts.verbatim_plan`, `scripts.fact_sources`). Verbatim sentences from
   the concept's cited primary/authoritative/news sources first; no model call
   when they cover every usable source, reach three supported facts, or there
   is no usable source; otherwise `claims.plan_evidence` (unchanged) on the
   usable sources only. Measured: 32.8 s → 3.7 s of Ollama time on the
   baseline run's prompt (as a job, projected ~14 s including the 14B load,
   against 44 s), and no call at all in 4 of the 13 stored plans.
2. **Outline and narration sharing their prompt head: built, measured, off**
   (`scripts.narration_request`, `SCRIPT_SHARED_PREFIX`, default off). The
   option opens the narration call with the outline's system prompt and
   leading block so the prompt cache serves it. Measured (section 3): no prompt
   time saved and shorter narration, so production prompts are unchanged
   (byte-identical with the flag off); narration part 2 already reuses part
   1's head.
3. **Model calls cost one round trip per poll** (`remote_inference`). The job
   state and the run's cancel flag are one autocommit statement; enqueue is
   one autocommit statement; the poll interval is 1 s (was 3 s); timeline
   events and the usage row go through one ordered background writer instead
   of five inline sessions per call. A cancel is still seen within one poll.
4. **The ideation model loads while the run retrieves**
   (`remote_inference.prewarm`, `intelligence._prewarm_ideation`,
   `PREWARM_MODELS`, default on). One tiny job per run, queued when retrieval
   starts; a current worker only loads the model (no prompt head: the 27B MLX
   runner does not reuse one, section 3); an older worker answers
   `{"ok": true}` in a few tokens.
5. **The first idea is shown while the model is still writing the others**
   (`intelligence._early_idea_reader`, `partial_candidates`,
   `early_qualified`). The device already streams its output to the job every
   1.5 s; the run reads it on each poll, and the first complete concept that
   passes every gate the finished reply goes through (schema, quality filter,
   coverage, repeats, scoring and creative defects, video-only evidence,
   curiosity) is saved and shown at once, then scripted first. Each gate is per
   concept or depends only on the concepts before it, so the verdict on a
   prefix is the verdict on the whole reply. Skipped when the optional model
   critique is on.
6. **Pre-ideation overlap** (`execute_topic_run`). The demand searches (topic
   only), the ideation context reads and the warm-up start with retrieval; the
   searches' answer is discarded if retrieval shows YouTube failing. The gap
   follow-up is skipped when every follow-up source is YouTube and the pack
   already holds at least nine audience videos (ideas read three): over the 23
   runs of 2026-12-01..03 it cost 8.4-9.8 s and added 20 videos in 4 runs and
   nothing in the rest. The channel context brief was already persisted
   (`channel_context.load_context`) and read once per run; unchanged.

Device (`local/worker_client.py`), takes effect when the worker LaunchAgent
restarts:

7. The "running on" progress call is sent alongside the model instead of
   before it; warm-up jobs are handled (`warm_model`); after a job the idle
   worker polls every 0.5 s for 45 s (the run's next call arrives a few seconds
   later) instead of every `--interval` (3 s); usage now reports
   `prompt_eval_ms` and `eval_ms` so first-token time can be attributed.

Routing defaults and the single heavy slot: see section 5.

## 7. Expected critical path after the change

Computed for the baseline run (e8fe7bf2 evidence and prompts) from the
measured components: Ollama timings in production conditions (27B prompt
evaluation 145-158 tok/s, generation 33 tok/s average over the five runs; 14B
prompt 250 tok/s, generation 27 tok/s; loads 7.7 s and 4.3 s), 0.31 s per
autocommit statement and 0.95 s per pooled session. The device-endpoint cost
(claim, completion) is unchanged by this branch and is taken as 2.5 s each,
inferred from the 9-15 s each job spent outside Ollama. These are projections,
not a measured end-to-end run (section 8).

**First qualified idea**

| Step | Before s | After s |
|---|---|---|
| plan, retrieve (demand searches, context reads and the 27B load now run inside it) | 16.3 | 16.3 |
| demand / cluster / gap / qualify | 14.8 | 1.7 |
| ideation context reads | 2.9 | 0.6 |
| ideation call to the first idea: cloud enqueue and events | 2.2 | 0.6 |
| device claim | ~4 | ~3 (0.5 s hot poll) |
| 27B load | 7.7 | 0 (loaded during retrieval) |
| prompt evaluation (1,841 tokens) | 12.7 | 12.7 |
| generation until a qualified concept is complete | 43.5 (all three) | 14.5 (the first) |
| completion, detection, gating, save | ~19 | ~2.8 (stream post, 1 s poll, gates) |
| **total** | **122.9 (measured)** | **≈ 52** |

If the first concept fails a gate, the next one finishes ~14.5 s later (≈ 67 s;
the third ≈ 81 s). When none qualifies, the run behaves as before.

**First complete script** (from the same start)

| Step | Before s | After s |
|---|---|---|
| ideation reply complete, gated and saved | 122.9 | ≈ 88 |
| evidence plan (focused call; no call when nothing usable) | 52 (44 job + 8 gap) | ≈ 14 (incl. the 14B load) |
| outline (1,206 prompt, ~530 completion tokens) | 42 | ≈ 31 |
| narration part 1 (~1,130 tokens) | 67 | ≈ 52 |
| narration part 2 (~350 tokens) | 34 | ≈ 20 |
| claims, completeness, save | ~4 | ~2 |
| **total** | **322.1 (measured)** | **≈ 207** |

Targets: first qualified idea < 90 s and first complete script < 300 s are
both met by the projection with margin (≈ 52-81 s and ≈ 207 s). The deadlines
and quality gates are unchanged.

## 8. Not done here (owners)

- The device endpoints (`worker_protocol.py`: device auth writes two rows in a
  session on every request, the claim is a session) still cost several round
  trips per claim and per completion. Folding `current_device`'s two UPDATEs
  into one autocommit statement and the claim into autocommit would take
  another ~2-4 s off every model call.
- The numbers in section 7 for the cloud-side changes are computed from the
  measured components (round trips, Ollama timings); they need one end-to-end
  run (`scripts/e2e_research_flow.py`) after the API container, the research
  worker and the worker LaunchAgent are restarted, which was not done here (not
  this change's call). Watch `counters.first_idea_seconds`,
  `first_idea_early`, `first_script_seconds` and the per-job `prompt_eval_ms`.
- Retrieval (16 s) is now the largest fixed block before the first idea; it
  belongs to the connectors.
- The ideation routing A/B in section 5 (10 prompts, quiet machine).
