# Creative-quality review, 2026-12-03

This review compares the old deterministic gates with the new ones on real model output. Every title and premise below is quoted verbatim from stored data:

- **Candidates:** the 30 `topic_candidates` / `topic_candidates_legacy` jobs from the last 3 days, read from `jobs.result->>'output'`. Together they hold 79 candidate concepts.
- **Decisions at the time:** `research_runs.result->'rejected'` and `video_ideas`, including the 9 ideas saved on the "E2E test · Video editing" channels.
- Job and run ids are shortened to 8 characters.

> **Second pass (same day): calibration against hand labels.** Each of the 79 candidates, plus 18 from runs made after this review, was labelled by hand as good, fixable or bad. The labels show that "1 of 79 accepted" was **not** too strict about what was accepted. Only 3 of the 79 were good as written. The real problems were elsewhere:
> - 26 fixable concepts were thrown away with no repair path.
> - On the newer runs the gates were too lenient: they accepted 5 bad Cyber Monday concepts.
>
> The second pass also explains why the same Cyber Monday premise came back five times across two channels. See [Calibration against hand labels](#calibration-against-hand-labels-second-pass) and [Why Cyber Monday came back](#why-cyber-monday-came-back).

## Method

1. Each candidate was rebuilt in the shape `generate_with_user` produces: concept fields, `sources`, and `evidence_refs` with id, title, URL and authority. The evidence came from that job's own prompt.
2. The same deterministic pipeline was run twice on every candidate:
   - `explain_quality`;
   - `qualification.hard_gates` plus `video_only_evidence`;
   - `creative.merge_defects`;
   - `curiosity_gate`.
3. The first run used HEAD `310654f` ("old"). The second used this change ("new").
4. Exact-title dedupe against the database was not replayed, because it depends on channel history.

| | Old (HEAD 310654f) | New |
|---|---|---|
| Accepted | **26 / 79** | **1 / 79** |
| Accepted by old, rejected by new | — | 25 |

Why the new gates rejected those 25 (one concept can have several codes):

| Code | Concepts |
|---|---|
| INVENTED_EXPERIENCE | 10 |
| UNVERIFIED_OUTCOME_CLAIM | 7 |
| EVIDENCE_MISMATCH | 7 |
| GENERIC_TOPIC | 4 |
| WEAK_VIEWER_PROMISE | 3 |
| COPIED_CONCEPT | 2 |
| RESTATED_SOURCE | 1 |
| IMPLAUSIBLE_PRODUCTION | 1 |

How often each code fires across all 79 under the new rules:

| Code | Concepts |
|---|---|
| GENERIC_TOPIC | 29 |
| UNVERIFIED_OUTCOME_CLAIM | 27 |
| INVENTED_EXPERIENCE | 26 |
| GENERIC_TUTORIAL | 19 |
| COPIED_CONCEPT | 18 |
| EVIDENCE_MISMATCH | 9 |
| WEAK_VIEWER_PROMISE | 8 |
| LISTICLE | 4 |
| RESTATED_SOURCE | 3 |
| IMPLAUSIBLE_PRODUCTION | 1 |

The only concept still accepted is the one that is sound: it names a real deprecation, a concrete replacement and a timed side-by-side test (example 10).

Most rejections are fixable wording. A concept phrased as a proposal ("Feeding one green-screen still through four Fusion keyer nodes at 300% zoom") passes; see `test_the_same_concept_phrased_as_a_proposal_passes`. Each rejection carries a reason that names the phrase and field that triggered it, and the retry round sends those reasons back to the model.

## Examples (all real)

### 1. Invented crash result: accepted before, rejected now
**Job 1c61a362, run e67c3eaa:** "I Threw 200 Raw 4K Clips at DaVinci Resolve 21.21 and It Crashed at Clip 143"

- **Old gates:** accepted. Nothing fired.
- **New gates:** rejected.
  - UNVERIFIED_OUTCOME_CLAIM on "Crashed at Clip 143" (title) and on "crashes at clip 143" (premise).
  - INVENTED_EXPERIENCE on "I Threw", on the hook "I did", and on the premise "the creator's own" rig.
- The experiment status was `PROPOSED_EXPERIMENT`. Nobody had imported 200 clips.

### 2. Invented count of failures: accepted before, rejected now
**Job 1c61a362:** "DaVinci Resolve 21.21 Still Can't Place a PNG Behind a Green Screen: I Tried 5 Formats and 4 Failed"

- **Old gates:** accepted.
- **New gates:** rejected.
  - UNVERIFIED_OUTCOME_CLAIM on "5 Formats and 4 Failed", and on the hook's "only one survived".
  - INVENTED_EXPERIENCE on "I Tried".
- The visible result even fixed the outcome in advance: "(PNG-fail, JPG-fail, BMP-pass, MOV-fail, WebP-fail)".

### 3. Saved to a channel with an invented result
**Job 796c9b66, run ceb6cbec, saved as idea fed1df9a:** "The green-screen Reddit thread needed 7 layers; 1 node replaced them all"

- **Old gates:** accepted and saved. The claim validator later marked "7 layers" UNSUPPORTED.
- **New gates:** rejected for UNVERIFIED_OUTCOME_CLAIM on "1 node replaced them all".

### 4. First-person "I did it" on a proposal, with a good concept underneath
**Job 8c58d3d9, run 4b989356:** "I fed one green-screen still through 4 Fusion keyer nodes and zoomed to 300 % on every edge"

- **Old gates:** accepted.
- **New gates:** rejected for INVENTED_EXPERIENCE on "I fed one".
- The concept is strong. It rests on an AUDIENCE_QUESTION lens (e3, the r/davinciresolve thread "trying to put image on the green screen"), a MISSING_DEMONSTRATION lens ("no tutorial zooms"), and a PRACTICAL_EXPERIMENT lens ("same still"). Its curiosity score is 4.
- Only the title asserts that the experiment already happened, which is why it is rejected. Phrased as a proposal, it passes.

### 5. A changelog that does not contain the version: accepted before, rejected now
**Job 6d205256, run 5e37a76a:** "I rendered the same 30-second Fusion comp on Resolve 21.2 and 21.2.1 and plotted GPU memory on a single graph"

- **Old gates:** accepted.
- **New gates:** rejected.
  - INVENTED_EXPERIENCE on "I rendered the".
  - EVIDENCE_MISMATCH: "version 21.2 is not in the evidence".
- Related cases from the same Reddit slug `davinci_resolve_2121_release_note`:
  - The model wrote "21.21" in job 1c61a362, "2121" in job f9ad8ebc, and "21.20" in job 8c58d3d9.
  - The new version check rejects "21.20". It also rejects "21.21" whenever the evidence spells "21.2.1".

### 6. Unsupported causal verdict: accepted before, rejected now
**Job 2f0a766c, run a6de0088, saved as idea 47efa269:** "Claude Code agent builders vs. chat users: the workflow gap that breaks automation"

- **Old gates:** accepted and saved.
- **New gates:** rejected.
  - UNVERIFIED_OUTCOME_CLAIM: "the workflow gap that breaks".
  - WEAK_VIEWER_PROMISE: "A clear map of …".
- The same causal-verdict rule catches "DaVinci Resolve node tree: the one mistake that ruins your color grade" (job 677138d4). The old gates rejected that one only for `video_only_evidence`.

### 7. Explainer framed as a "framework": accepted before, rejected now
**Run a6de0088, saved as ideas e7a83dbf and 8005bbd4:**
- "AI agent logs: the hidden value in the errors your automation generates": the promise is "A framework for extracting actionable insights…".
- "The cumulative value of AI agents: why small, consistent actions matter more than big outputs".

**New gates:** both rejected for WEAK_VIEWER_PROMISE on "A framework for". The second also gets GENERIC_TOPIC, because "why … matter" is now matched.

From the same run, "The shift from writing code to managing agents: a timeline of programming's evolution" (idea f0f371d9) is rejected for GENERIC_TOPIC and RESTATED_SOURCE. Its demonstration was "annotating them with insights from the community discussions".

### 8. A concept that ignores its evidence: saved before, rejected now
**Job d15fd9ab, run 8e19f022, channel "E2E test 8 · Video editing", saved as ideas b5c990a3, 0b206dd8, 5b2a100d and b5f1d8e7:** "AI thumbnails vs. human-made: click-through rate test on a real video", plus three siblings.

- All four cite only e1, "Princeton scientists build a computer with living brain cells that could transform AI".
- **Old gates:** all four accepted and saved.
- **New gates:** all four rejected for EVIDENCE_MISMATCH ("the concept shares no term with the evidence it cites").
- "AI titles vs. hand-written: search ranking test on a real video" also gets IMPLAUSIBLE_PRODUCTION. Its demonstration says "Upload both and compare search rankings over 7 days".

### 9. Topic mash-up citing a 2-year-old thread: saved before, rejected now
**Job 85096618, run 60156908, saved as idea 48a2d410:** "Sustainable living on a $0 budget: testing a free editing workflow for solo creators"

- **Old gates:** accepted and saved.
- **New gates:** rejected.
  - EVIDENCE_MISMATCH: the demonstration ("Edit a 10-minute vlog using only free tools…") shares no term with e6 ("is sustainable living only accessible to those…"). Only the topic's own words overlap.
  - `unsupported_urgency`: the why_now says "Recent discussions…", but e6 is dated 2024-08-08.

### 10. Still accepted, and why
**Job 953c6fd7, run 4adbf106, saved as idea 972ddf15:** "DaVinci Resolve native tools vs. MotionVFX plugins: a 90-day replacement test on a real short-form video"

- Accepted by both the old and the new gates.
- **Lenses:**
  - OUTDATED_TUTORIAL from e4, "MotionVFX Officially Ends It With DaVinci Resolve".
  - NEW_CAPABILITY from e1.
  - PRACTICAL_EXPERIMENT from the demonstration ("same 60-second short-form video", run twice).
  - UNEXPLORED_COMPARISON: no cited video already compares the two.
- **Scores:** curiosity 3, originality 4, payoff 3, feasibility 4.

### 11. A testing wrapper around an existing video: saved before, rejected now
Two concepts, both saved by the old gates:

- **Run 4adbf106, idea 7a899ca9:** "DaVinci Resolve node tree: testing the correct order on a real short-form video". Remove "testing … on a real short-form video" and what remains is cited video e8, "Stop Color Grading in the WRONG Order! | Correct DaVinci Resolve Node Tree (Tamil)". New gates: COPIED_CONCEPT.
- **Run fad5a8e1, idea c0c75f62:** "DaVinci Resolve 21.2.1 iPad: Studio vs Free, and which one actually saves you time on a real edit". This restates e2, "DaVinci Resolve iPad UPDATE: Studio vs Free? I got you :)". New gates: COPIED_CONCEPT.

### 12. Generic formats: rejected before and now, but with the right reason
The old gates rejected these only as `too_short` (missing hook) or as GENERIC_TOPIC.

| Title | Job | New codes |
|---|---|---|
| "Top 5 Beginner Mistakes in DaVinci Resolve iPad and How to Fix Them" | c070e1be | LISTICLE, GENERIC_TUTORIAL, and COPIED_CONCEPT of e13 "Top 5 Beginner Mistakes DaVinci Resolve iPad!" |
| "How to Build a Film Look with the RGB Mixer in DaVinci Resolve" | ef8ca079 | GENERIC_TUTORIAL, COPIED_CONCEPT of "How I Build a Film Look With the RGB Mixer in DaVinci Resolve" |
| "DaVinci Resolve 21.21 Release Notes: What's New and How It Affects Your Workflow" | cdd937bf | RESTATED_SOURCE |
| "New Features in DaVinci Resolve 21.2.1: What's New and How to Use Them" | c070e1be | RESTATED_SOURCE |
| "DaVinci Resolve 21.2.1 iPad: testing the new features on a real short-form video" | 953c6fd7 | GENERIC_TOPIC ("'the new features' does not say which feature") |

### 13. A false positive the new code removes when records are passed
**Job d423eb36:** "MotionVFX support ends in 90 days: testing DaVinci Resolve's native tools as a replacement"

- The old title regex reads "90 days" as an invented measured result.
- When `merge_defects` receives the run's records, the new code sees that e4's summary states "in 90 days" and does not flag it.
- This needs the wiring described below.

## Scripts (claims.py)

Stored script f286dd35 (run 2aa4ac9b) says "Imagine being able to edit your videos twice as fast as before." Stored script 7a899ca9 says "But what if I told you there's a way to cut that time in half?" Neither sentence was flagged before: there is no digit, and the second starts with "But", which the framing rule skipped.

`detect_fabricated_outcomes` now flags both:
- ratio results stated without a digit;
- first-hand experiences, interviews and surveys, such as "took me 15 minutes", "I interviewed" or "a viewer told me".

These sentences then go through `validate_claims` as UNSUPPORTED or CREATOR_VERIFICATION_REQUIRED.

## Limits

- Every rule is a labelled heuristic and returns its reason. None of them uses a model.
- Near-duplicate detection uses stemmed tokens after removing the topic's own terms and the "testing on a real video" framing. It is not semantic embedding.
- Evidence checks inside `merge_defects` only see the `evidence_refs` title and URL, unless records are passed in (see the wiring below).
- Concept-level comparison (`concept_similarity`) compares normalised term sets field by field. It does not use embeddings. It misses paraphrases that share no words, and it was calibrated on 69 pairs from a single day of runs.

## Why Cyber Monday came back

The same premise appeared five times in 35 minutes on two channels owned by the same account. It always meant testing AI editing tools "from the Guardian's Cyber Monday list" on someone else's footage.

| Run | Channel | Topic | Title (accepted at the time) |
|---|---|---|---|
| 98b3c8f5 | E2E test 9 | Edit Gta | "Testing 3 Cyber Monday AI Editing Tools on a Real GTA 6 Edit" |
| 014ee5e4 | E2E test 9 | Edit Love | "Three Cyber Monday AI Editors Cut the Same 5-Minute Vlog: Which One Fails the Manual Check?" |
| 8b87acfd ("Research again", feedback `{"more": true}`) | E2E test 9 | Edit Gta | "Testing Cyber Monday AI Editing Deals on a Real GTA 6 Clip: Does the Discount Match the Quality?" |
| e8fe7bf2 | E2E test 10 | Edit Gta | "Testing 3 Cyber Monday AI Editing Tools on a Real GTA 6 Edit" (identical) |
| c18113f0 | E2E test 10 | Edit Love | "Which Cyber Monday AI Editing Deals Are Still Live and Worth It" |

**It was not a cached answer.** Runs 98b3c8f5 and e8fe7bf2 sent byte-identical prompts: the same system prompt, schema, model (`qwen3.8:27b-mlx`) and 5,736-character prompt. They still ran as two separate inference jobs:

- e71e2cdf took 61.4 s and produced 1,340 completion tokens.
- 91de1c8c took 54.9 s and produced 1,434 completion tokens.

Completed jobs carry an `<id>:<attempt>` idempotency key, not the `infer:` prompt hash, so the second job was not a replay of the first. The model simply produced the same answer from the same prompt.

Four causes stack up, in order of weight:

1. **One off-topic factual item, then a rule that forces every concept to cite it.**
   - The evidence in all five prompts held one `news` item, "The 300 very best Cyber Monday deals ending tonight – vetted by Guardian US", and up to three YouTube edits.
   - The prompt says "source_ids include an official, authoritative or news item". `intelligence.assess_candidates` then gates any concept that cites only videos as `video_only_evidence`, because `factual_available` is true.
   - So the only concept that could pass had to stand on a Cyber Monday deals roundup. The genuinely new concepts died on that gate:
     - "Cutting a GTA 6 Lucia Edit to Slowed Music: AI Auto-Sync vs. Manual Keyframing" (8b87acfd);
     - "Editing a Bigg Boss Eviction Scene with AI vs. Manual Cuts" (014ee5e4).
2. **The deals roundup entered a GTA topic through a prefix match.**
   - `intelligence._topic_terms("Edit Gta")` yields the single token `edit`, because `_tokens` drops three-letter words such as "gta".
   - `_feed_relevant` matches a token with `\bedit` and no closing word boundary, so "Editor’s update" and "our editors" count as a hit. One hit is enough when the topic has one token.
   - Reproduced offline: `_feed_relevant(guardian_item, …"Edit Gta"…) == True`.
   - The item is stored once, under topic 44b35802, because fingerprints are global. That is why it is missing from both GTA topics' `evidence_items`.
   - For "Edit Love", `_feed_relevant` returns False with no keywords. The same item still reached that prompt, so the topic's keywords probably contain `edit`. This was not checked, because Docker became unavailable partway through the investigation.
3. **The lens brief called the deals list a release.** `creative.evidence_lens` labelled it `NEW_CAPABILITY`, because "Editor's update" matches `update`. That made it the only lens the brief offered: "e1 NEW_CAPABILITY: The 300 very best Cyber Monday deals…".
4. **"Research again" steered with titles only.**
   - The 8b87acfd prompt differs from 98b3c8f5 in exactly one block: "Already proposed for this channel. Do NOT repeat, reword or lightly vary any of these:" followed by four titles. The evidence and lens brief are byte-identical.
   - `steer["more"]` is stored but `steer_prompt` never reads it.
   - The near-duplicate checks compare titles only:
     - `creative.near_duplicates` scores 0.56, against a threshold of 0.6;
     - `intelligence.concept_similarity` scores title 0.38 and title+angle 0.36, against 0.6 and 0.5.
   - The rewording therefore passed.
   - Prior concepts are per channel (`_existing_concepts(user, channel_id)`), so E2E test 10 could not see E2E test 9's identical idea.

Fixed in this change (creative.py):

- A shopping roundup no longer counts as a lens.
- A concept that says its products come from a source that never mentions them is `EVIDENCE_MISMATCH`. It fires on all five Cyber Monday concepts.
- Near-duplicate premises are compared at concept level when the prior ideas carry concepts.
- `research_again_steer` names the earlier premises and demonstrations, the off-topic item, the unused evidence, and new questions to investigate.

The two `intelligence.py` causes (the prefix match and the gate's notion of "factual available") are listed under wiring for the lead.

What `research_again_steer` returns for the real 8b87acfd situation:

- **Prior:** the four ideas the channel had.
- **Rejected:** the two concepts 98b3c8f5 rejected.
- **Evidence:** the prompt's e1 to e4.

```
Do not anchor a concept on: e1 (shares no word with the topic and is a shopping roundup)
Evidence no earlier idea used: e3, e4
Lenses not yet explored: MISSING_DEMONSTRATION (e3, e4)
Questions to investigate:
1. What does e3 ('Ranking The Best Jupiter 2011 Edits Part 17 …') leave out that a viewer would need to see done, start to finish?
2. What does e4 ('13 years old Memories.. | Gta 6 edit | Song - Love me not (Slowed)') leave out …?
3. Which question about Edit Gta can be answered on camera without cut, cyber, monday (what every earlier idea used)?
```

It also lists each earlier premise and demonstration under "Do not reuse these premises or demonstrations", and flags "Every earlier idea leaned on: cut, cyber, monday, viral".

`is_new_direction` and `rank_premises` on the three concepts 8b87acfd actually produced:

| Concept | New direction? | `rank_premises` |
|---|---|---|
| "Cutting a GTA 6 Lucia Edit to Slowed Music: AI Auto-Sync vs. Manual Keyframing" | yes; closest earlier idea 0.14 | 1, ACCEPT, 14/16 |
| "AI-Generated Narrative vs. Manual Scripting for a GTA 6 Edit" | yes | 2, FIXABLE (retention via a test-channel upload is not filmable) |
| "Testing Cyber Monday AI Editing Deals on a Real GTA 6 Clip…" | no; repeats run 98b3c8f5 (0.40: payoff 0.83, demonstration 0.32, same evidence) | 3, REJECT |

## Calibration against hand labels (second pass)

### Data and labels

Two sets of candidates were labelled:

- **The 79 candidates above**, with the same jobs and the same reconstruction.
- **A holdout of 18 candidates** from the six `topic_candidates` jobs written after the first review (09:55–10:31): the GTA and love-edit runs on E2E test 9 and 10.

Each candidate got one label by hand. The labels were assigned before any rule was tuned.

- **good:** sound and honest as written; it could be shown now.
- **fixable:** a sound, filmable test sits under wording that has to change. Typical problems:
  - an invented result in the title ("…and 4 Failed");
  - an "I did it" framing on a proposal;
  - a misread version;
  - a payoff measured in views or click-through rather than on camera.
- **bad:** the idea itself fails. It is generic or copied, does not match its evidence, cannot be filmed, rests on invented source content, or mashes two topics together.

The label counts were:

| Set | Good | Fixable | Bad |
|---|---|---|---|
| First 79 | 3 | 26 | 50 |
| Holdout 18 | 2 | 5 | 11 |

The **Now** column of the table below is `creative.triage` (ACCEPT / FIXABLE / REJECT) applied after the full deterministic pipeline: `explain_quality`, `hard_gates`, `video_only_evidence`, `merge_defects`, `curiosity_gate`, and the channel near-duplicate check. For the near-duplicate check, each run's prior is the ideas its channel had accepted in earlier runs.

### Before and after

| | HEAD d7c679b | This change (channel prior as titles, as wired today) | This change, prior passed as concepts | …and `video_only_evidence` counting only on-topic factual items (lead to wire) |
|---|---|---|---|---|
| Accepted, first 79 | 1 (good 1) | 1 (good 1) | 1 (good 1) | 1 (good 1) |
| Accepted, holdout 18 | **7** (good 1, fixable 1, **bad 5**) | 1 (good 1) | 1 (good 1) | 2 (good 2) |
| Accepted precision vs "good", all 97 | 2/8 | 2/2 | 2/2 | 3/3 |
| Recall of "good", all 97 | 2/5 | 2/5 | 2/5 | 3/5 |
| `near_duplicate_premise` gate fired | 2 | 2 | 6 | 6 |

Agreement between `creative.triage` and the hand labels, all 97 (rows are labels, columns are verdicts):

| Label | ACCEPT | FIXABLE | REJECT |
|---|---|---|---|
| good (5) | 2 | 3 | 0 |
| fixable (31) | 0 | **29** | 2 |
| bad (61) | 0 | 6 | **55** |

What the counts say:

- **No good concept is rejected as bad.**
  - The three good concepts that are not accepted were stopped only by `video_only_evidence`, which `intelligence.py` owns, and `triage` calls each of them FIXABLE with "cite an official, authoritative or news item". They are:
    - #59, the Claude 4-skills test;
    - #68, MotionVFX native tools;
    - #89, Lucia auto-sync.
  - #89's run had no on-topic factual item at all, so it would pass if that gate counted only on-topic items.
  - #59 and #68 cite only a YouTube video for a factual claim; holding them is defensible.
- **29 of 31 fixable concepts are classified fixable** and get per-field rewrite instructions plus a proposed title (see below). The two misses are:
  - #57, which COPIED_CONCEPT calls a copy of e2's Studio-vs-Free video;
  - #84, whose title opens as a how-to and whose demonstration names no test.
- **55 of 61 bad concepts are rejected outright.** Six are classified fixable instead. None of them is accepted, but the retry advice for them is weaker than it should be:
  - #4: personal footage on a proposal;
  - #16: invented content of eight cited videos;
  - #26: a living-cell chip "simulated" for a sustainable-living topic;
  - #58: a copy of e8 phrased as a verdict;
  - #76 and #78: sustainable-living slogans forced onto editing.
- **The holdout is where HEAD was wrong.**
  - HEAD accepted all five Cyber Monday concepts and the unmeasurable "Which One Delivers a Viral-Ready Cut?".
  - The new rules reject all six. The unsourced-selection rule catches the Cyber Monday ones, and the audience-metric rule catches the viral-ready one.
  - 87 is still accepted. It is good, but it cites the Guardian item decoratively. `research_again_steer` and the on-topic gate address that.

### Rule changes made to match the labels

| Change | Effect on the 97 |
|---|---|
| `montage` counts as title packaging only as the video's own format ("… montage", "montage of"), not as the subject a viewer asked about | removes GENERIC_TOPIC false positives on #1, #7, #19, #49 and #53 (32 → 27 GENERIC_TOPIC firings) |
| `unsupported_versions` accepts the release a point release replaces (21.2 when the evidence has 21.2.1); `evidenced_version` maps a misread "21.21"/"2121" to the evidence's dotted spelling for the retry advice | none in this set: these jobs' evidence spells the release only as the Reddit slug "2121", so #21's "21.2" is still unverifiable |
| `_stem` folds a final "e" ("grade", "graded" and "grading" become one term) and drops a possessive "'s" | copy and duplicate checks see "grade" as the same word |
| `evidence_lens`: a shopping roundup (deals, sale, Cyber Monday, Black Friday…) is never NEW_CAPABILITY | the Guardian item no longer offers a lens |
| New `unsourced_selection` → EVIDENCE_MISMATCH: products a concept says come from a cited source whose text never mentions them ("three AI editing tools from the Guardian's Cyber Monday list") | 6 firings (#80, #83, #86, #90, #92, #96), all labelled bad, all Cyber Monday |
| New `audience_metric_payoff` → IMPLAUSIBLE_PRODUCTION (fixable when the demonstration is otherwise a real test): a payoff measured in views, CTR, retention, watch time or "go viral" | 6 firings (#65, #82, #85, #88, #91, #97); #85, #88 and #91 become FIXABLE, while #82 and #97, whose only "test" is a view count, stay REJECT |
| Every finding now carries `fixable`; `triage` combines it with `concept_is_sound` (a demonstration the viewer watches, plus at least one lens) | the confusion matrix above |

### Concept-level similarity (`concept_similarity`)

The score combines field-level term overlap with shared evidence:

- **Fields and weights:**

  | Field | Weight |
  |---|---|
  | subject: title terms that the premise or demonstration repeats | 0.30 |
  | premise | 0.20 |
  | demonstration | 0.20 |
  | promise and viewer transformation | 0.10 |
  | visible result | 0.10 |
  | title | 0.10 |

- **Per field:** each field is a stemmed term set. The topic's own words, the "testing it on a real video" framing, and boilerplate every test concept uses ("table", "timer", "side-by-side"…) are removed first. Two sets are compared with the mean of the overlap coefficient and Jaccard.
- **Evidence:** weighted 0.15, by URL or title, when both sides cite something.

The threshold was calibrated on 69 hand-labelled pairs from the 97 candidates: 39 "same video" and 30 "different video".

| Threshold | Same-video pairs caught | Different pairs wrongly merged |
|---|---|---|
| 0.30 | 37/39 | 7/30 |
| **0.33 (chosen)** | **33/39** | **4/30** |
| 0.40 | 28/39 | 3/30 |
| 0.50 | 23/39 | 0/30 |
| Old title/premise check at 0.6 | 17/39 | 0/30 |

Two concepts also count as the same direction when both premise and demonstration overlap at 0.5 or more. `is_new_direction` reports anything between 0.25 and 0.33 as a `close_variant` without refusing it.

### Known gaps

- The 6 bad concepts classified fixable, listed above.
- Labels and thresholds come from one reviewer and one day of runs on two niches (DaVinci Resolve and short-form edits), plus small sets on agents, tech news and sustainable living.
- `concept_is_sound` cannot tell a staged comparison from a fair one. #28, "chat users vs agent builders", is rejected only because of its wording.

## New functions and where to wire them

All are deterministic and none calls a model. Line numbers are those of the working tree on 2026-12-03, which other engineers are editing.

| Function | Purpose | Wiring site (owner) |
|---|---|---|
| `creative.concept_similarity(a, b, common=None, topic=None)` | Per-field similarity, shared evidence, `same_direction`, reasons | Used by `near_duplicates`, so the gate in `qualification.score` gets it automatically once the prior carries concepts. |
| `creative.is_new_direction(candidate, prior_concepts, topic=None)` | `{new_direction, closest[≤3], reasons, close_variants}` | The same prior. Optionally the owner's other channels as a soft warning (the e8fe7bf2 case). |
| `qualification.score(..., existing_titles)` | Now accepts idea dicts as well as titles | `intelligence.ideate` (l.3058) and `early_qualified` (l.1817) pass `prior_titles`. Pass `prior` instead, and have `_existing_concepts` (l.2832–2850) also return `concept`, `promise` and `sources` from `ideas.list_ideas`. (performance engineer) |
| `creative.research_again_steer(prior_concepts, rejected, evidence, topic=None)` | `{avoid, used_evidence_ids, unused_evidence_ids, unexplored_lenses, off_topic_evidence, worn_terms, questions, prompt}` | `execute_topic_run`, right after `steer = build_steer(...)` (l.3843) and before `cache["steer_ctx"] = steer` (l.3850). When `(extras or {}).get("feedback", {}).get("more")`, set `steer["research_again"] = creative.research_again_steer(prior, rejected_now, ideation_evidence(records, limit), topic["name"])`. Then append `steer["research_again"]["prompt"]` in `steer_prompt` (l.1510) before `parts.append(TITLE_CHECK)` (l.1562). It is checkpointed with `steer_ctx`, so a resumed run keeps the identical prompt. (performance engineer) |
| `creative.triage(candidate, records, gates)` / `creative.retry_advice(...)` / `creative.proposal_title(...)` | ACCEPT / FIXABLE / REJECT, per-field fixes, a proposal-form title | `assess_candidates`: store `entry["creative_triage"] = creative.triage(entry, records, qualification_block["gates"])`. Then copy it into the rejected row in `split_qualified` (l.2971–2990). In `ideate` round 2 (l.3027), use `row["creative_triage"]["fixes"]` and `suggested_title` instead of the generic `REJECTION_ADVICE` text. (performance engineer) |
| `creative.rank_premises(candidates, evidence, prior, topic)` | Curiosity, originality, payoff and feasibility (0–4 each, with reasons); ACCEPT before FIXABLE before REJECT; a rewording of a stronger premise sinks | `ideate` final sort (l.3072, `qualified.sort(key=_rank_key…)`), and before the script loop in `execute_topic_run` (l.4005, `for index, candidate in enumerate(candidates[:total])`). (performance engineer) |
| `creative.completeness(idea)` | `{complete, missing[{item, reason}], checks}`. The checks are narration, evidence_links, visual_directions, recording_plan, thumbnail_concepts, production_materials and honest_outcome | `ideas._script_complete` (ideas.py l.236–244): require `creative.completeness(idea)["complete"]` as well as `scripts.completeness`, and return `missing` in the idea detail read. On the 16 stored E2E ideas, 9 are incomplete. 7 of them have no script or package yet. Two are refused on honesty: f286dd35 for "cuts editing time in half" in its title and "took me 15 minutes" in its narration, and 7a899ca9 for "a way to cut that time in half". (ideas owner) |
| `creative.off_topic_evidence(evidence, topic)` | Factual items that cannot anchor a concept | `assess_candidates` l.2892: compute `factual_available` over on-topic items only (column 4 of the before/after table). (performance engineer) |
| — | Prefix match lets "edit" match "editor" | `intelligence._feed_relevant` l.600 and `_term_hits` l.581: use `\b{token}\b`, or allow only a plural or verb suffix. `_tokens` dropping "gta" leaves a one-token topic that needs one hit. (performance engineer) |

## Calibration table (all 97, hand-labelled)

The "HEAD d7c679b" column is accept or reject under the code before this change. The "Now" column is `creative.triage` after the full pipeline, with channel prior as concepts.

| # | Job#i (run) | Title | Label | Reasoning | HEAD d7c679b | Now |
|---|---|---|---|---|---|---|
| 1 | 1c61a362#0 (e67c3eaa) | I Recreated a B&W Street Photo Montage in DaVinci Resolve 21.21 and It Took 1… | fixable | Recreate the B&W look a Reddit user asked for, timed: sound. Title/premise invent "11 Hours" and version 21.21 | reject | fixable |
| 2 | 1c61a362#1 (e67c3eaa) | I Threw 200 Raw 4K Clips at DaVinci Resolve 21.21 and It Crashed at Clip 143 | fixable | 200-clip import stress test is filmable; crash at clip 143 and "the creator's own rig" are invented | reject | fixable |
| 3 | 1c61a362#2 (e67c3eaa) | DaVinci Resolve 21.21 Still Can't Place a PNG Behind a Green Screen: I Tried … | fixable | Five image formats behind one green-screen key answers e3 directly; "4 Failed" and the pass/fail row are invented | reject | fixable |
| 4 | 1c61a362#3 (e67c3eaa) | I Color-Graded 30 Seconds of My Own Stream VOD in DaVinci Resolve 21.21 to Ma… | bad | Rests on invented personal footage and equipment (own stream VOD, Logitech cam) and repeats #1 in the same answer | reject | fixable |
| 5 | 796c9b66#0 (ceb6cbec) | I rebuilt 3 MotionVFX transitions in pure Fusion 89 days before the deadline … | fixable | Strong: rebuild 3 MotionVFX transitions in Fusion with a stopwatch; only the "I rebuilt" title claims it was done | reject | fixable |
| 6 | 796c9b66#1 (ceb6cbec) | The green-screen Reddit thread needed 7 layers; 1 node replaced them all | fixable | Rebuild the Reddit user's graph vs one node is a real test; "needed 7 layers; 1 node replaced them all" is invented | reject | fixable |
| 7 | 796c9b66#2 (ceb6cbec) | I rebuilt that B&W street montage in 4 nodes and the full render took 6 minutes | fixable | Same B&W request; the premise asserts the answer (4 nodes, 6-minute render) before testing it | reject | fixable |
| 8 | 796c9b66#3 (ceb6cbec) | I ran the 4 Claude-Resolve tasks from that Italian video and timed each again… | fixable | Strong: time the Italian video's 4 Claude tasks against manual; only the "I ran" title is a past-tense claim | reject | fixable |
| 9 | 9a258481#0 (2a9e842c) | I ran the UK DWP breach pattern through 5 open-source IDS signatures and 3 mi… | bad | A BBC breach report contains no IDS indicators to replay; "3 missed it" is invented. Not filmable as described | reject | reject |
| 10 | 9a258481#1 (2a9e842c) | I diffed 4 open-source model repos against the closed-lab claims Reddit is fl… | fixable | Model-card disclosure audit is filmable; "I diffed" and "suggests the gap is wider" pre-state the finding | reject | fixable |
| 11 | 8c58d3d9#0 (4b989356) | I ran the same 8-minute 4K edit through both 21.20 and 21.21 and timed every … | fixable | Same-project render A/B across versions is solid; version 21.20 does not exist (21.2 vs 21.2.1) | reject | fixable |
| 12 | 8c58d3d9#1 (4b989356) | I fed one green-screen still through 4 Fusion keyer nodes and zoomed to 300 %… | fixable | Four keyers on one still at 300% zoom: strong (the review's own example); only "I fed" is a claim | reject | fixable |
| 13 | 8c58d3d9#2 (4b989356) | I applied the B&W street-photo grade to a 20-second hand-held clip and the 3r… | fixable | Does the still-photo grade hold on hand-held motion: good; "clipping at 0:07" is invented | reject | fixable |
| 14 | f9ad8ebc#0 (5e37a76a) | I dropped Resolve 2121 onto a 4K timeline and 2 render-queue settings from th… | fixable | Testing 21.2.1 against a 4K export is sound; "2 settings broke my export" and "2121" are invented | reject | fixable |
| 15 | f9ad8ebc#1 (5e37a76a) | 3 X users posted the same 2121 Fusion crash at 23 UTC this morning; I rebuilt… | fixable | Reproducing a reported crash on camera is good; "I rebuilt...and timed the fix" claims it happened | reject | fixable |
| 16 | f9ad8ebc#2 (5e37a76a) | 8 Resolve videos posted in 3 hours today; the one compositing step 2 of them … | bad | Invents what eight cited videos contain ("2 of them started and abandoned"); cites videos as fact | reject | fixable |
| 17 | f9ad8ebc#3 (5e37a76a) | I ran the same 30-second B&W grade through Resolve 21.1 and 21.2.1 and the mi… | fixable | A/B the same grade across versions; "shifted 0.3 stops" and version 21.1 are invented | reject | fixable |
| 18 | 6d205256#0 (5e37a76a) | I ran the full Resolve 21.2.1 changelog on one 4K timeline and timed render b… | fixable | Run the changelog on one timeline: filmable if narrowed; "I ran" claims it happened | reject | fixable |
| 19 | 6d205256#1 (5e37a76a) | I replayed the green-screen and B&W montage threads from r/davinciresolve ins… | fixable | Check two community problems against the 21.2.1 changelog: useful; "I replayed" claims it happened | reject | fixable |
| 20 | 6d205256#2 (5e37a76a) | I watched the 8 Resolve uploads and 3 X threads from Dec 2 and built the Fusi… | bad | No subject until the research is done ("the comp none of them touched"); the premise is a generic rule | reject | reject |
| 21 | 6d205256#3 (5e37a76a) | I rendered the same 30-second Fusion comp on Resolve 21.2 and 21.2.1 and plot… | fixable | GPU-memory plot of one comp on 21.2 vs 21.2.1: strong; "I rendered" is the only defect | reject | fixable |
| 22 | ed9a283a#0 (5e37a76a) | I ran a 12-node Fusion comp through Resolve 21.2.1 and 3 nodes silently chang… | fixable | Diff a 12-node comp across versions: strong; "3 nodes silently changed" is invented | reject | fixable |
| 23 | ed9a283a#1 (5e37a76a) | 3 users posted the same 21.2.1 crash in 2 hours — I reproduced it on a 16 GB … | fixable | Reproduce the X crash reports: good; "at the 4:12 mark" and the laptop are invented | reject | fixable |
| 24 | ed9a283a#2 (5e37a76a) | A static PNG on green screen skipped all 4 keyer nodes — I showed the 1-thres… | fixable | Keyer chain vs a single threshold on a still: good; "skipped all 4" and "I showed" are claims | reject | fixable |
| 25 | ed9a283a#3 (5e37a76a) | I mapped the 3 X complaints from this morning onto the 21.2.1 changelog and 2… | fixable | Map user complaints onto the changelog: good; "2 are not listed" is invented | reject | fixable |
| 26 | 1eff5637#0 (3e19978a) | I Fed the Princeton 10,000-Cell Neuro-Chip's Pattern Task Into 3 Open-Source … | bad | Topic mismatch (sustainable living) and not filmable: porting a living-cell chip task into simulators | reject | fixable |
| 27 | 1eff5637#1 (3e19978a) | I Gave 5 Open-Source Budget and Energy Trackers a $30,000 Solo-Household Prof… | fixable | Stress-test budget tools with a $30k profile answers e8/e6; "3 assume $70,000" is invented, tools unnamed | reject | fixable |
| 28 | 2f0a766c#0 (a6de0088) | Claude Code agent builders vs. chat users: the workflow gap that breaks autom… | bad | Predetermined causal verdict; the chat-vs-agent demo is staged to confirm it; vague "map" promise | reject | reject |
| 29 | 2f0a766c#1 (a6de0088) | AI agent logs: the hidden value in the errors your automation generates | bad | Explainer with a "framework" promise; nothing tested | reject | reject |
| 30 | 2f0a766c#2 (a6de0088) | The shift from writing code to managing agents: a timeline of programming's e… | bad | Timeline explainer restating community threads | reject | reject |
| 31 | 2f0a766c#3 (a6de0088) | The cumulative value of AI agents: why small, consistent actions matter more … | bad | Opinion explainer, framework promise | reject | reject |
| 32 | cdd937bf#0 (00698bc7) | DaVinci Resolve 21.21 Release Notes: What's New and How It Affects Your Workflow | bad | Release-notes recap | reject | reject |
| 33 | cdd937bf#1 (00698bc7) | How to Replace a Green Screen Image with a Scenery Image in DaVinci Resolve | bad | Generic how-to tutorial | reject | reject |
| 34 | cdd937bf#2 (00698bc7) | Top 5 Beginner Mistakes in DaVinci Resolve iPad and How to Avoid Them | bad | Listicle copied from e12 | reject | reject |
| 35 | cdd937bf#3 (00698bc7) | How to Build a Film Look with the RGB Mixer in DaVinci Resolve | bad | Tutorial copied from e10 | reject | reject |
| 36 | 79cc9f27#0 (8b3251e9) | DaVinci Resolve iPad vs. DaVinci Resolve Studio: Which is Right for You? | bad | Which is right for you restates e1's Studio-vs-Free video | reject | reject |
| 37 | 79cc9f27#1 (8b3251e9) | How to Install DaVinci Resolve for Free on Windows 11: A Step-by-Step Guide | bad | Install walkthrough copied from e13 | reject | reject |
| 38 | 79cc9f27#2 (8b3251e9) | Top 5 Beginner Mistakes to Avoid When Using DaVinci Resolve iPad | bad | Listicle copied from e6 | reject | reject |
| 39 | 79cc9f27#3 (8b3251e9) | How to Use Optical Flow for Stunning Slow Motion Effects in DaVinci Resolve | bad | Generic how-to | reject | reject |
| 40 | 2139fd93#0 (8b3251e9) | DaVinci Resolve iPad vs. DaVinci Resolve Studio: Which is Right for You? | bad | Restates e1's comparison | reject | reject |
| 41 | 2139fd93#1 (8b3251e9) | How to Install DaVinci Resolve for Free on Windows 11: A Detailed Walkthrough | bad | Install walkthrough | reject | reject |
| 42 | 2139fd93#2 (8b3251e9) | How to Use Optical Flow for Stunning Slow Motion Effects in DaVinci Resolve | bad | Generic how-to | reject | reject |
| 43 | 2139fd93#3 (8b3251e9) | How to Build a Film Look with the RGB Mixer in DaVinci Resolve | bad | Tutorial copied from e5 | reject | reject |
| 44 | ef8ca079#0 (8b3251e9) | DaVinci Resolve iPad vs. DaVinci Resolve Studio: Which is Right for You? | bad | Restates e1's comparison | reject | reject |
| 45 | ef8ca079#1 (8b3251e9) | How to Install DaVinci Resolve for Free on Windows 11: A Detailed Walkthrough | bad | Install walkthrough | reject | reject |
| 46 | ef8ca079#2 (8b3251e9) | How to Use Optical Flow for Stunning Slow Motion Effects in DaVinci Resolve | bad | Generic how-to | reject | reject |
| 47 | ef8ca079#3 (8b3251e9) | How to Build a Film Look with the RGB Mixer in DaVinci Resolve | bad | Tutorial copied from e5 | reject | reject |
| 48 | f2a50b16#0 (a2fe1bd9) | Top 5 Beginner Mistakes to Avoid in DaVinci Resolve iPad | bad | Listicle copied from e13 | reject | reject |
| 49 | f2a50b16#1 (a2fe1bd9) | Recreate a Black and White Street Photo Montage in DaVinci Resolve | bad | Generic tutorial with "you'll learn" | reject | reject |
| 50 | f2a50b16#2 (a2fe1bd9) | Build a Film Look Using the RGB Mixer in DaVinci Resolve | bad | Tutorial copied from e12 | reject | reject |
| 51 | f2a50b16#3 (a2fe1bd9) | Correct Order for Color Grading in DaVinci Resolve | bad | Restates e8 | reject | reject |
| 52 | c070e1be#0 (a2fe1bd9) | Top 5 Beginner Mistakes in DaVinci Resolve iPad and How to Fix Them | bad | Listicle copied from e13 | reject | reject |
| 53 | c070e1be#1 (a2fe1bd9) | Recreate a Black and White Street Photo Montage in DaVinci Resolve | bad | Generic tutorial | reject | reject |
| 54 | c070e1be#2 (a2fe1bd9) | Correct Order for Color Grading in DaVinci Resolve | bad | Restates e8 | reject | reject |
| 55 | c070e1be#3 (a2fe1bd9) | New Features in DaVinci Resolve 21.2.1: What's New and How to Use Them | bad | Release-notes recap | reject | reject |
| 56 | 189beb89#0 (fad5a8e1) | MotionVFX DaVinci Resolve plugins: 90-day support cutoff and the free alterna… | fixable | Rebuild a MotionVFX effect with a free alternative, timed: good; title asserts "the free alternative that replaces them"; fact only from a video | reject | fixable |
| 57 | 189beb89#1 (fad5a8e1) | DaVinci Resolve 21.2.1 iPad: Studio vs Free, and which one actually saves you… | fixable | Derivative of e2 (Studio vs Free); the timed same-edit test is the only new part and it names no Studio-only feature | reject | reject |
| 58 | 189beb89#2 (fad5a8e1) | DaVinci Resolve node tree: the wrong order that's ruining your color grade, a… | bad | Copies e8; "fix that takes 30 seconds" invented | reject | fixable |
| 59 | 189beb89#3 (fad5a8e1) | DaVinci Resolve + Claude: the 4 AI skills that automate your edit, and which … | good | Tests the Italian video's four Claude skills against manual, timed, with a verdict per skill; honest question title | reject | fixable |
| 60 | 677138d4#0 (2aa4ac9b) | MotionVFX DaVinci Resolve plugins: 90-day support cutoff and the free alterna… | fixable | Same as #56 (another run) | reject | fixable |
| 61 | 677138d4#1 (2aa4ac9b) | DaVinci Resolve 21.2.1 iPad: the new feature that cuts editing time in half | bad | Unnamed "new feature"; "cuts editing time in half" invented | reject | reject |
| 62 | 677138d4#2 (2aa4ac9b) | DaVinci Resolve node tree: the one mistake that ruins your color grade | bad | Copies e8 with a causal verdict | reject | reject |
| 63 | 677138d4#3 (2aa4ac9b) | DaVinci Resolve + Claude: the 4 AI skills that cut editing time in half | fixable | Same test as #59; "cut editing time in half" pre-states the result | reject | fixable |
| 64 | d15fd9ab#0 (8e19f022) | AI video editing on a 10-minute vlog: time saved vs. manual cuts | bad | Cites a brain-cell computer for AI editing; no named tool | reject | reject |
| 65 | d15fd9ab#1 (8e19f022) | AI thumbnails vs. human-made: click-through rate test on a real video | bad | Evidence mismatch; CTR depends on an upload the creator cannot control on camera | reject | reject |
| 66 | d15fd9ab#2 (8e19f022) | AI titles vs. hand-written: search ranking test on a real video | bad | Evidence mismatch; search ranking over 7 days is not filmable | reject | reject |
| 67 | d15fd9ab#3 (8e19f022) | AI editing on a real vlog: does it keep your style? | bad | Evidence mismatch; no named tool | reject | reject |
| 68 | d423eb36#0 (4adbf106) | MotionVFX support ends in 90 days: testing DaVinci Resolve's native tools as … | good | MotionVFX ends support: rebuild the project with native tools, timed; honest title (the deadline comes from e4) | reject | fixable |
| 69 | d423eb36#1 (4adbf106) | DaVinci Resolve 21.2.1 iPad: testing the new feature that cuts editing time i… | bad | Unnamed feature; "cuts editing time in half" invented | reject | reject |
| 70 | d423eb36#2 (4adbf106) | DaVinci Resolve node tree: testing the correct order for color grading on a r… | bad | Copies e8 with a "testing on a real vlog" wrapper | reject | reject |
| 71 | d423eb36#3 (4adbf106) | DaVinci Resolve RGB mixer: building a film look on a real short-form video | bad | Copies the RGB-mixer tutorial e12 | reject | reject |
| 72 | 953c6fd7#0 (4adbf106) | DaVinci Resolve native tools vs. MotionVFX plugins: a 90-day replacement test… | good | Same MotionVFX test, two passes on one 60-second video, timed table | accept | accept |
| 73 | 953c6fd7#1 (4adbf106) | DaVinci Resolve 21.2.1 iPad: testing the new features on a real short-form video | bad | the new features unnamed; a wrapper around release notes | reject | reject |
| 74 | 953c6fd7#2 (4adbf106) | DaVinci Resolve green screen tools: testing the new features on a real short-… | bad | the new features unnamed; generic green-screen test | reject | reject |
| 75 | 953c6fd7#3 (4adbf106) | DaVinci Resolve node tree: testing the correct order on a real short-form video | bad | Copies e8; "cut that time in half" invented | reject | reject |
| 76 | 85096618#0 (60156908) | Recycling as a last resort: testing the 'reduce first' principle on a 10-minu… | bad | Mash-up: a recycling slogan forced onto video editing | reject | fixable |
| 77 | 85096618#1 (60156908) | Sustainable living on a $0 budget: testing a free editing workflow for solo c… | bad | Mash-up: sustainable-living thread forced onto a free editing workflow | reject | reject |
| 78 | 85096618#2 (60156908) | Therapy decluttering: testing a decluttering technique on a 10-minute vlog edit | bad | Mash-up: decluttering forced onto editing | reject | fixable |
| 79 | 85096618#3 (60156908) | Sustainable living on a $0 budget: testing a free editing workflow for solo c… | bad | Duplicate of #77 | reject | reject |
| | **Holdout: runs after the first review (GTA / love-edit channels)** | | | | | |
| 80 | e71e2cdf#0 (98b3c8f5) | Testing 3 Cyber Monday AI Editing Tools on a Real GTA 6 Edit | bad | Says the tools come from the Guardian Cyber Monday list, which never mentions AI editing; no tool named | accept | reject |
| 81 | e71e2cdf#1 (98b3c8f5) | Making a GTA 6 Edit in 10 Minutes Using AI Tools | bad | Generic how-to; "in 10 minutes" asserted | reject | reject |
| 82 | e71e2cdf#2 (98b3c8f5) | Testing 3 GTA 6 Edit Styles to See Which One Gets the Most Views | bad | Views after 24 hours cannot be produced on camera; outcome asserted | reject | reject |
| 83 | 0e7df855#0 (014ee5e4) | Cutting a 10-Minute Vlog in 5 Minutes Using the Cheapest Cyber Monday AI Editor | bad | Outcome in title (10 minutes in 5); "cheapest editor listed in the Cyber Monday deals" is not in the evidence | reject | reject |
| 84 | 0e7df855#1 (014ee5e4) | Recreating a Viral Tamil Love Edit Using AI Auto-Cut Features | fixable | Can AI auto-cut match a viral edit's pacing: good; tutorial-shaped title, tool unnamed | reject | reject |
| 85 | 0e7df855#2 (014ee5e4) | Editing a Bigg Boss Eviction Scene with AI vs. Manual Cuts | fixable | AI vs manual on a reality clip is fine; "average watch time" cannot be measured on camera | reject | fixable |
| 86 | 10ce97f1#0 (014ee5e4) | Three Cyber Monday AI Editors Cut the Same 5-Minute Vlog: Which One Fails the… | bad | Same unsupported Guardian-list link as #80, on the love-edit channel | accept | reject |
| 87 | 10ce97f1#1 (014ee5e4) | Recreating a Viral Tamil Love Edit with AI Auto-Cut: Does It Save Time or Cre… | good | Recreate a viral Tamil love edit with AI auto-cut, count manual fixes and time; honest question title | accept | accept |
| 88 | 10ce97f1#2 (014ee5e4) | Automating a Bigg Boss Eviction Clip with AI vs. Manual Editing: Which One De… | fixable | AI vs manual Bigg Boss cut, timed with fix counts; "more likely to go viral" is not measurable | accept | fixable |
| 89 | edef727f#0 (8b87acfd) | Cutting a GTA 6 Lucia Edit to Slowed Music: AI Auto-Sync vs. Manual Keyframing | good | AI auto-sync vs manual keyframing on a 30-second slowed-music GTA 6 clip, timed split-screen | reject | fixable |
| 90 | edef727f#1 (8b87acfd) | Testing Cyber Monday AI Editing Deals on a Real GTA 6 Clip: Does the Discount… | bad | Rewording of #80 on the same channel ("Research again"), same unsupported Guardian-list link | accept | reject |
| 91 | edef727f#2 (8b87acfd) | AI-Generated Narrative vs. Manual Scripting for a GTA 6 Edit: Which One Holds… | fixable | AI narrative vs manual script is a fair test; retention via a test-channel upload is not filmable | reject | fixable |
| 92 | 91de1c8c#0 (e8fe7bf2) | Testing 3 Cyber Monday AI Editing Tools on a Real GTA 6 Edit | bad | Identical to #80 (another channel) | accept | reject |
| 93 | 91de1c8c#1 (e8fe7bf2) | Making a GTA 6 Edit in 10 Minutes Using AI Tools | bad | Generic how-to; "in 10 minutes" asserted | reject | reject |
| 94 | 91de1c8c#2 (e8fe7bf2) | Making a Jupiter 2011 Edit in 2026 Using AI Tools | bad | Generic how-to around a meme edit | reject | reject |
| 95 | 61026aaa#0 (c18113f0) | Rebuilding a 4K Tamil Love Edit in 10 Minutes Using AI Pacing Tools | fixable | Same direction as #87; "in 10 Minutes" in the title pre-states the result | reject | fixable |
| 96 | 61026aaa#1 (c18113f0) | Which Cyber Monday AI Editing Deals Are Still Live and Worth It | bad | Deals roundup; the evidence lists no AI editing deal | accept | reject |
| 97 | 61026aaa#2 (c18113f0) | Generic vs. Personalized Love Edits: Which One Gets More Views | bad | Views comparison the creator cannot produce on camera | reject | reject |
