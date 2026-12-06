# Creative Playbook — `creative-playbook-1` (2026-12-03)

The prose half of `api/app/playbook.py`. The ideation prompt, the deterministic gates in
`api/app/creative.py` and Today's Best Opportunities (`api/app/opportunities.py`) all read the
code; this document says where every rule comes from. When a rule changes, bump
`PLAYBOOK_VERSION` and this heading together. `tests/unit/test_playbook_opportunities.py`
checks that both carry the same version and every principle id.

## Labels

Each principle carries exactly one label:

- **PLATFORM GUIDANCE**: an official YouTube or Google page, linked.
- **CREATOR-REPORTED method**: a creator describing how they work, in an interview, talk or
  their own published material, linked.
- **OBSERVED pattern**: visible across many public videos. There is no single source and
  nothing was counted.
- **EDITORIAL HYPOTHESIS**: reasonable but unproven. It is ours, and it should be tested
  against the creator's own results.

### What this playbook does not contain

- **No numbers.** It has no CTR, retention, revenue or analytics figures. Some sources quote
  numbers about their own channels; those are left out.
- **Nothing copied.** No titles, scripts, thumbnails or identities are copied. Every principle
  is paraphrased.
- **No transcripts.** No transcripts were scraped. Two creator sources (Tom Scott; Colin and
  Samir's guest compilation) were read as caption-derived or edited copies. They are marked
  below, so treat their wording as approximate.
- **One excluded source.** A widely circulated "production guide" PDF was reported as leaked
  internal material. It is deliberately **not** used.

## Principles

| Id | Area | Label | Principle | Source |
|---|---|---|---|---|
| **P1** | topic | PLATFORM_GUIDANCE | Check how the idea fits the channel and what unique angle this creator brings. | [YouTube Help: Explore Inspiration tab](https://support.google.com/youtube/answer/15575509) |
| **P2** | topic | CREATOR_REPORTED | Familiar to the niche, with one twist; most videos stay close to the core audience. | [Colin and Samir: The new rules of YouTube from Paddy Galloway](https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway) |
| **P3** | topic | CREATOR_REPORTED | Do not remake what already exists; find your own angle on it. | [Marques Brownlee on the Y Combinator blog](https://ycombinator.com/blog/marques-brownlee-on-building-an-audience-and-other-advice-for-creators) |
| **P4** | curiosity | CREATOR_REPORTED | Start from the belief or misconception the viewer already holds, then resolve it. | [Derek Muller, 'An element of truth' (University of Sydney)](https://sydney.edu.au/news-opinion/news/2024/11/05/the-element-of-truth.html) |
| **P5** | curiosity | CREATOR_REPORTED | Aim for something the viewer has not seen before, not a restated headline. | [Mark Rober on ReThinking with Adam Grant (TED transcript)](https://www.ted.com/podcasts/how-mark-rober-hides-science-vegetables-in-viral-videos-transcript) |
| **P6** | title_thumbnail | PLATFORM_GUIDANCE | Packaging says what the video is about; key words first; the thumbnail is one large, readable idea. | [YouTube Help: Thumbnail & title tips](https://support.google.com/youtube/answer/12340300), [YouTube Help: A/B test titles & thumbnails](https://support.google.com/youtube/answer/16391400) |
| **P7** | title_thumbnail | PLATFORM_GUIDANCE | Title and thumbnail must match the video; a click the video does not honour costs watch time. | [YouTube Blog: On YouTube's recommendation system](https://blog.youtube/inside-youtube/on-youtubes-recommendation-system/), [YouTube Help: Thumbnail & title tips](https://support.google.com/youtube/answer/12340300) |
| **P8** | title_thumbnail | CREATOR_REPORTED | Packaging may compress the real content into a question; it must never deceive. | [Veritasium, 'We Need To Talk About Clickbait'](https://www.veritasium.com/videos/2021/8/17/we-need-to-talk-about-clickbait) |
| **P9** | title_thumbnail | HYPOTHESIS | Title and thumbnail carry different halves: the title names the subject, the thumbnail shows the tension. | — |
| **P10** | hook | PLATFORM_GUIDANCE | The opening confirms the click: show the promised subject in the first seconds. | [YouTube Help: Measure key moments for audience retention](https://support.google.com/youtube/answer/9314415) |
| **P11** | hook | OBSERVED | A hook opens a question; it does not state the conclusion the video is meant to reach. | — |
| **P12** | progression | CREATOR_REPORTED | Keep momentum with a steady supply of new problems; link beats with 'but' and 'therefore'. | [Colin and Samir: The YouTube Playbook in 37 minutes (guest compilation)](https://www.youtube.com/watch?v=8XSssH3B_Dk) |
| **P13** | progression | PLATFORM_GUIDANCE | Bring compelling material forward; a gradual decline means interest fades over time. | [YouTube Help: Measure key moments for audience retention](https://support.google.com/youtube/answer/9314415) |
| **P14** | visual | CREATOR_REPORTED | Show rather than narrate; find concrete examples before filming. | [Johnny Harris, Storybench interview](https://www.storybench.org/?p=12011) |
| **P15** | visual | CREATOR_REPORTED | Wrap the lesson inside a story or spectacle so the viewer learns without noticing. | [Mark Rober on ReThinking with Adam Grant (TED transcript)](https://www.ted.com/podcasts/how-mark-rober-hides-science-vegetables-in-viral-videos-transcript) |
| **P16** | clarity | CREATOR_REPORTED | Cut the research down to the few paragraphs that tell one story; the shortest complete way wins. | [Tom Scott on the WVFRM podcast (caption-derived copy)](https://rosetta.to/u/waveform/how-tom-scott-makes-videos), [Marques Brownlee on the Y Combinator blog](https://ycombinator.com/blog/marques-brownlee-on-building-an-audience-and-other-advice-for-creators) |
| **P17** | payoff | CREATOR_REPORTED | Plan the payoff before filming; the video should land somewhere and make the viewer feel something. | [Colin and Samir: The YouTube Playbook in 37 minutes (guest compilation)](https://www.youtube.com/watch?v=8XSssH3B_Dk), [Mark Rober on ReThinking with Adam Grant (TED transcript)](https://www.ted.com/podcasts/how-mark-rober-hides-science-vegetables-in-viral-videos-transcript) |
| **P18** | payoff | PLATFORM_GUIDANCE | Satisfaction, not the click, is what is valued: the payoff must deliver what was promised. | [YouTube Blog: On YouTube's recommendation system](https://blog.youtube/inside-youtube/on-youtubes-recommendation-system/) |
| **P19** | feasibility | HYPOTHESIS | A solo creator wins with concepts filmable with gear and software they already own, in one session. | — |
| **P20** | feasibility | HYPOTHESIS | A test or comparison earns its cost only when its result is genuinely unknown and is the point of the video. | — |
| **P21** | topic | HYPOTHESIS | News is a reason to make a video now, not the video: the title carries the question the news raises. | — |

Two notes on sources:

- The Explore Inspiration tab page (`answer/15575509`) says the tab is being phased out from
  August 2026. Its guidance on fit, unique angle and hooks still stands.
- The A/B-test page (`answer/16391400`) says winners are picked on watch time, not on
  click-through rate. That is why P7 and P18 treat a click the video does not honour as a cost.

## Twelve premise archetypes

A broad subject is not a video, and neither is "subject + I test it". Before this change the
ideation instruction defined the demonstration as "the concrete thing built, run, compared or
broken". Its only worked example was a side-by-side cook-off. The model answered with a test or
a comparison for nearly every concept, which is the "forced, expensive experiments" the owner
reported.

Every concept now picks one archetype. A test is one archetype among twelve.

| Code | Why a viewer clicks | What they watch for | Payoff | Typical effort |
|---|---|---|---|---|
| HIDDEN_DISCOVERY | something most users never notice | the search, then why it matters | the hidden thing revealed and used | quick |
| COUNTERINTUITIVE_EXPLANATION | a belief the audience holds is wrong (P4) | the mechanism, step by step | why, and what to do instead | moderate |
| USEFUL_EXPERIMENT | a result nobody can guess (P20) | setup, surprise | the result, measured in one session | moderate |
| UNANSWERED_QUESTION | a question viewers ask that videos leave open | wrong answers ruled out | the answer worked out on screen | quick |
| TECHNICAL_BREAKTHROUGH | something just became possible | before vs the new way | done once, start to finish | moderate |
| UNEXPECTED_CONNECTION | two things never linked | the thread between them | the link made visible | moderate |
| FAILURE_INVESTIGATION | something broke for people | suspects ruled out | the cause, and how to avoid it | moderate |
| REAL_WORLD_STORY | a dated real event with stakes | what happened next | how it ended, what it means | moderate |
| TRANSFORMATION | a recognisable "before" | each change and its effect | the after next to the before | moderate |
| MISSING_RESOURCE | the reference viewers cannot find | the map built in order | a reusable chart, preset or checklist | quick |
| PRACTICAL_SOLUTION | a named, painful problem | why the usual fix fails | the problem gone on screen | quick |
| ACCESSIBLE_DEMONSTRATION | a complex idea people find intimidating | one analogy or visual per part (P15) | the viewer can picture it | moderate |

**Factual vs craft archetypes.** The factual archetypes are counterintuitive explanation,
technical breakthrough, unexpected connection and real-world story.

- A factual archetype must cite an official, authoritative or news item. Otherwise the
  `video_only_evidence` gate applies.
- A craft archetype rests on what the creator does on screen. A viewer's question (a forum
  thread or an existing video) is its evidence.
- Only a **declared** archetype lifts the gate. A guessed one never does.

## Every concept answers six questions

| Question | Field |
|---|---|
| Why click? | `premise` (and title) |
| Why keep watching? | `why_keep_watching` |
| What genuinely interesting thing happens? | `demonstration` |
| What is the original contribution? | `unique_contribution` |
| What is the satisfying payoff? | `visible_result` |
| Can this creator realistically produce it? | `effort` plus `playbook.estimate_effort` |

`estimate_effort` is a labelled heuristic. It is not a prediction.

1. It starts from the archetype's baseline.
2. It raises the estimate for:
   - a long task (a full video, a 5-minute clip);
   - a task done twice ("with and without", "compare it to manual");
   - multi-day, interview or purchase work.
3. It flags gear the channel profile does not list. Gear the interest itself names, such as
   "NitroSense … RTX 4050", counts as owned. When the profile lists no equipment, the gear is
   only noted as "check you have".
4. The model's own estimate can raise the result, never lower it.

## Gates the playbook adds (`creative.DEFECTS`)

| Code | Principle | Fires on (real examples) | Repair |
|---|---|---|---|
| `SPOILED_HOOK` | P11, P10 | a hook that states the verdict the video sets out to find. Job d3aff3d8 (run 845b7f4d): "AI can't replace your color grading skills." on a proposed AI-vs-manual test | wording (fixable) |
| `FORCED_COMPARISON` | P20, P19 | a long task done twice to compare ("I test AI color grading on a 5-minute clip and compare it to manual grading"), or a broad question timed with a stopwatch ("Is Video Editing Still Worth Pursuing in 2026? I Test the Time … with and Without AI Tools", job 8659293b) | idea (reject) |
| `NEWS_AS_TITLE` | P21 | "<news item>: <generic act>": "DaVinci Resolve 21.2.1 on iPad: A Comprehensive Comparison…" (68396dca), "ICE's social media monitoring plan: protecting open-source projects…", "DWP cyber incident: testing open-source identity providers…" (28007838) | wording (fixable when the idea under it is sound) |

### Changed gates

- **`GENERIC_TUTORIAL` and `concept_is_sound`.** Both used to accept only a *test* (timed,
  counted, side by side) as "something happens on screen". They now accept any **payoff
  device** (`creative.payoff_device`):

  | Device | What happens |
  |---|---|
  | `fix` | a named symptom made to go away |
  | `reveal` | trace, map, annotate, read the real document |
  | `resource` | a chart, preset or checklist the viewer keeps |
  | `transformation` | the before turned into the after |
  | `test` | a measurement or a side-by-side run |

  A craft fix, transformation or resource also needs no evidence lens when a cited item shows
  the same problem exists. A walkthrough where nothing happens is still a generic tutorial.
- **`quality_scores`.**
  - Payoff: +1 for any payoff device, where only a test used to count.
  - Feasibility: −1 for a forced comparison and −1 for a heavy estimate.
- **`research_again_steer`.**
  - Questions no longer ask for a measurement on every lens.
  - The prompt names the archetypes earlier ideas used and writes each new candidate to a
    *different, unused* archetype (concept-level, not title-level).
  - Bare video links never seed a question or a direction.
  - The verbatim title list is dropped when the avoid list already names the concepts. Run
    c4c72f1c resubmitted four of those listed titles word for word.

## Per-channel playbooks (round 4)

The principles above are the same for every channel. Each channel also gets its **own**
playbook (`playbook.channel_playbook`, stored in `channel_playbooks`, migration 0088):

- **Signature formats.** Eight generic creative mechanisms (`playbook.MECHANISMS`: *The Wrong
  Tool for the Job*, *Myth Court*, *Explained With the Wrong Thing*, *The Rescue Clock*,
  *Hidden Button Hunt*, *Crossover Episode*, *Fail Forensics*, *What If, But Small*), each tied
  to one premise archetype. They are scored against the creator's persona
  (`api/app/persona.py`): personality traits, recording modes, boundaries, effort preference,
  and formats the creator picked. Up to four that the creator can record become the
  signature formats, instantiated with the creator's own subjects.
- **Why each fits** cites persona fields. **What it borrows** cites a *principle* from a
  reference creator profile (`api/app/competitor_intel.py`) with the public videos behind it.
- **Originality.** Mechanisms are generic and ours; principles are paraphrased; no title,
  script, thumbnail or persona of another channel is reused.
- `persona.creative_brief(channel_id)["formats"]` carries the top three as
  `{name, mechanism, example_shape}`. This is round-4 contract #1.

Reference-creator profiles describe topic selection, premise patterns, humour, formats,
title patterns, title-framed hooks and production complexity from public metadata only.
Thumbnails are listed, not analysed. Every profile carries these caveats: public view counts
do not prove causation, and CTR, retention, revenue, audience overlap and psychology are
never stated.

## Prompt cost (measured on the build machine, characters ÷ 4 ≈ tokens)

| Prompt | Before | After |
|---|---|---|
| `CONCEPT_INSTRUCTION` + closing steer | ~3,555 chars | ~3,800 chars (+~60 tokens) |
| Completion fields per concept | 7 concept fields | 9: `archetype` and `effort` are enums; `why_keep_watching` is added; `viewer_transformation` is no longer required |
| Today's slate (one call, ~7 cards, 3 interests) | n/a | 5,800–6,500 chars of prompt, about half a topic-run ideation prompt (2,500–3,600 tokens measured on the 27B) |

## Verification (2026-12-03)

### Root causes found in real data

1. **Tests and comparisons were forced by the instruction and the gates.**
   - The instruction defined the demonstration as "built, run, compared or broken" and gave a
     side-by-side cook-off as its only example.
   - `GENERIC_TUTORIAL` and `concept_is_sound` counted only a test as "something happens".
   - The payoff score gave +1 only for a test.
   - `research_again` questions asked for a measurement on every lens.
2. **The owner's clean run (845b7f4d) kept its weakest idea.**
   - Three of its four concepts were refused only by `video_only_evidence`, including
     "I fix muddy colors in a 10-second clip using a single node". A colour-grading channel's
     evidence is videos and threads.
   - The survivor was the forced AI-vs-manual comparison with a spoiled hook.
   - Each topic run also stops ideating once one concept qualifies (`ideate`, "one qualifying
     concept is enough"). So a daily pipeline of three interests yields at most about three
     ideas, and usually one.
3. **"Research again" repeated earlier titles word for word.**
   - Job 92dca31a (run c4c72f1c) received the steer "Already proposed … do NOT repeat". It
     answered with four titles copied exactly from that list, all refused as `already_covered`.
   - That prompt came from the older code on the shared database: the steer listed titles only.
4. **The model wrote news items as titles.** Examples: "<release> on iPad: …",
   "<incident>: testing …".

### Gate recalibration on stored real candidates

`scripts/replay_creative_gates.py` replays the stored outputs of every `topic_candidates` job
still in the managed database: 26 jobs and 66 candidates (read-only). It runs them through the
gates at the pre-overhaul commit `2b2f22c` and through this version. The data is in
`benchmarks/creative_calibration/2026-12-03-playbook-1.json`.

The 97-row review set cannot be fully replayed, because 18 of its 27 jobs have since been
deleted from the database.

| Label set | Gates | good | fixable | bad | Bad accepted | Good rejected |
|---|---|---|---|---|---|---|
| 31 rows of the 2026-12-03 review still in the DB | 2b2f22c | – | 22 FIX | 6 REJ, 3 FIX | 0 | 0 |
| 31 rows of the 2026-12-03 review still in the DB | playbook-1 | – | 22 FIX | 5 REJ, 4 FIX | 0 | 0 |
| 35 newer candidates, labelled by Agent E under this playbook | 2b2f22c | 5 ACC, 1 REJ | 3 ACC, 3 FIX, 4 REJ | 3 ACC, 1 FIX, 15 REJ | **3** | **1** |
| 35 newer candidates, labelled by Agent E under this playbook | playbook-1 | 5 ACC, 1 FIX | 2 ACC, 5 FIX, 3 REJ | 1 ACC, 2 FIX, 16 REJ | **1** | **0** |

What changed between the two versions:

- **Rejected now, accepted before:**
  - "Is Video Editing Still Worth Pursuing in 2026? I Test the Time … with and Without AI Tools"
    (`FORCED_COMPARISON`).
  - "DWP cyber incident: testing open-source identity providers…" (`NEWS_AS_TITLE`).
- **No longer rejected:** "I fix muddy colors … single node" (now FIXABLE; it is ACCEPT when
  the concept declares its archetype).
- **Still accepted, though it is bad:** dda2e120#3. Its chart of "cumulative value over time"
  is data nobody has.
- **One regression against the old labels:** 6d205256#2 moved from REJECT to FIXABLE. It is
  still not accepted.
- **Labelling caveat:** one reviewer labelled the newer set on one day. Treat it as a direction
  check, not a benchmark.

### Real before/after on the same stored evidence

Setup:

- Model: guarded calls (`scripts/bench_models.Guard`) to `qwen3.8:27b-mlx`, three calls in
  total, made only while no real inference job was queued.
- "Before" is what the production model actually returned to the old prompt. These are stored
  job outputs, not re-runs.
- "After" keeps the old prompt's creator lines and evidence block byte-for-byte. Only the
  instruction and the steer are new.

**Colour grading (job d3aff3d8 → run 845b7f4d).** Prompt 3,552 tokens; 2,010 completion
tokens; 104.8 s wall. The before call was 3,602 / 1,161 / 84.7 s.

| Before (stored) | Gates | After (new prompt) | Archetype, effort | Gates |
|---|---|---|---|---|
| I test AI color grading on a 5-minute clip and compare it to manual grading — hook "AI can't replace your color grading skills." | REJECT (spoiled hook, forced comparison) | The 'Muddy' Color Grade Fix: Why Your Shadows Look Dead | PRACTICAL_SOLUTION, quick | ACCEPT |
| I turn my color grades into eyeshadow palettes and test them on a model | ACCEPT (heavy: needs a model) | The 'Guess the Movie' Color Grade Challenge: What It Teaches You | ACCESSIBLE_DEMONSTRATION | ACCEPT |
| I fix muddy colors in a 10-second clip using a single node | ACCEPT | AI Color Grading: The 3 Tasks It Actually Fails At | COUNTERINTUITIVE_EXPLANATION | REJECT (spoiled hook) |
| I match Alia Bhatt and Ranveer Singh film palettes to their release years | ACCEPT | 'New to Color Grading' Reddit Thread: 3 Mistakes I See Every Week | MISSING_RESOURCE | REJECT (listicle, invented habit) |

- **Better:** the after set has four different archetypes, and no title doubles a long task.
- **Not solved:** the model still states verdicts and invents habits; the gates catch both.
- **Net:** two producible concepts on each side. The after pair is quicker to make and does not
  rest on a model or a comparison.

**AI agents, "Research again" (job 92dca31a → run c4c72f1c).** Prompt 3,778 tokens; 2,029
completion tokens; 185.8 s wall. The before call was 3,412 / 1,632 / 129.5 s.

- **Before:** all four titles were copied from the channel's earlier ideas: "Claude Code agent
  builders vs. chat users…", "AI agent logs…", "The shift from writing code…", "The cumulative
  value of AI agents…". `is_new_direction` = False on 4 of 4.
- **After:** `is_new_direction` = True on 4 of 4, each written to a different unused archetype:

  | After title | Archetype | Gates |
  |---|---|---|
  | Why Your AI Agent Is Failing: The Hidden Cost of Context Window Management | FAILURE_INVESTIGATION | ACCEPT |
  | Claude Code Agent vs. Human: The 10-Minute Debugging Duel | COUNTERINTUITIVE_EXPLANATION | FIXABLE (payoff states the result) |
  | The 5-Minute AI Agent That Replaces Your Entire DevOps Pipeline | TECHNICAL_BREAKTHROUGH | REJECT (overclaim) |
  | The 10-Minute AI Agent That Replaces Your Entire Research Workflow | UNEXPECTED_CONNECTION | REJECT (overclaim) |

  The new directions are real. Half of them are hype, which the new title-overclaim check
  refuses.

**Today's slate (channel 20d31de4, stored evidence of three interests).** Prompt 2,070 tokens;
2,343 completion tokens; 139.5 s wall; one call proposing seven premises.

- **Kept (3):**

  | Card | Archetype, mix | Notes |
  |---|---|---|
  | NitroSense on the Acer Nitro V15 | UNANSWERED_QUESTION, quick, timely | |
  | The 90-Day MotionVFX Countdown | REAL_WORLD_STORY, timely | FIXABLE: needs a factual source |
  | Guitar VFX and Color Nodes | UNEXPECTED_CONNECTION, high curiosity | FIXABLE |

- **Dropped (4), with reasons:**
  - an evidence mismatch;
  - a copy of an existing "guess the movie" video;
  - two generic titles. One hook invented "solves 80% of problems", which is now caught.
- **Stated reason:** "3 distinct, producible opportunities out of 7 proposed (4 failed the
  creative gates)".
- **Prompt change after this call:** the card prompt now asks for 8–14-word titles and lists
  the full banned-packaging list. This has not been re-measured, because the three-call budget
  was spent.

### End to end on the isolated stack (SIMULATED device)

Setup: `clipdesk-iso-e` with database `clipdesk_iso_e`. The real evidence of channel 20d31de4
was copied into a fresh channel. The device is the SIMULATED one from `scripts/qa_journeys.py`.

- **Generate.**
  - The slate job was queued and answered.
  - The slate finished in about 2 s, with cards that carry every field and dated evidence.
  - Fewer than five cards came back, and the slate gave its reason.
- **Card actions.** Each of these worked:
  - Save for later.
  - Dismiss.
  - Find a different angle: a `opportunity_angle` job ran and its new card replaced the old
    one, which is marked `replaced`.
  - Research selected: one child topic run per card, with `feedback.opportunity` seeded.
  - Research this again: it reused the running child.
- **Child runs.** Both finished: one `done` with 1 idea, one `partially_completed`.
- **Daily pipeline (`channel_daily.v2`).**
  - Its new `opportunities` stage wrote that day's slate, `report_id` included, and the report
    carries it.
  - The simulated cards repeated earlier ones, so the slate held 0 cards, with the stated
    reason "4 repeated an earlier idea".
