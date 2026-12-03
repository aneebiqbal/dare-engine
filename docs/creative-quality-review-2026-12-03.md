# Creative-quality review, 2026-12-03

This review compares the old deterministic gates with the new ones on real model output. Every title and premise below is quoted verbatim from stored data:

- **Candidates:** the 30 `topic_candidates` / `topic_candidates_legacy` jobs from the last 3 days, read from `jobs.result->>'output'`. Together they hold 79 candidate concepts.
- **Decisions at the time:** `research_runs.result->'rejected'` and `video_ideas`, including the 9 ideas saved on the "E2E test · Video editing" channels.
- Job and run ids are shortened to 8 characters.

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
