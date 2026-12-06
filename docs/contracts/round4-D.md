# Round 4 contract #4: the idea artifact (owner: agent D)

Producer: `api/app/creative_lab.py` (Creative Invention Lab), wired into the topic
research run's ideation stage (`intelligence.ideate_lab`). Every concept the lab
delivers is saved through the existing `ideas.save_concept`. The artifact is
**additive** and lives in the idea's existing `concept` JSON column, so no
migration is needed and older code that reads `concept` keeps working.

## Where to read it

- `GET /ideas/{idea_id}` — `idea.concept` holds every field below (raw).
- `GET /ideas/{idea_id}/artifact` — `{idea_id, title, hook, artifact}`; `artifact`
  is `null` for an idea made before the lab. `readiness` is recomputed from the
  idea's real script on every read.
- Python: `creative_lab.artifact_of(idea) -> dict | None`.

## Shape (`idea.concept`, all keys optional for older ideas)

| key | type | meaning |
| --- | --- | --- |
| `lab_version` | str | `creative-lab-1`; present means "made by the lab" |
| `premise_sentence` | str | the one exciting sentence (≤ ~22 words) |
| `target_audience` | str | who exactly, including newcomers |
| `reason_to_watch` | str | why a stranger keeps watching |
| `audience_problem_id` | str \| null | id from contract #3's problem map, null when the problem was read from evidence |
| `audience_problem_source` | `problem_map` \| `evidence_seed` \| `evidence` | where the problem came from |
| `audience_problem` | str | the real problem in plain words (legacy field) |
| `supporting_evidence_ids` | str[] | the run's positional evidence ids (`e1`…); `evidence_refs` on the idea carries their URLs |
| `original_contribution` | str | what this video adds that others do not |
| `mechanism` | str | one of `unexpected_combination, role_reversal, absurd_constraint, before_after, funny_misunderstanding, simple_invention, playful_challenge, tech_misbehaves, everyday_frustration, hidden_discovery, surprising_explanation, unexpected_ending, honest_experiment` |
| `mechanism_name` | str | human label |
| `humor_mechanism` | str | the specific gag and where the laugh lands |
| `funny_moment` | str | the room's original gag line |
| `twist` | str | the turn (written as a possibility, never an invented result) |
| `visual_direction` | str | framing, props, what is on screen |
| `viewer_payoff` | str | what the viewer sees or takes away at the end |
| `production_effort` | `{level: easy\|moderate\|hard, why}` | for this creator |
| `required_resources` | str[] | ordinary things the recording needs |
| `packaging` | `[{title, thumbnail: {composition, focal_point, contrast, text (≤ 4 words or null), curiosity}}]` | up to 3 honest, distinct options that passed the packaging checks |
| `readiness` | `concept_ready` \| `script_ready` | stored as `concept_ready`; the artifact endpoint recomputes it |
| `exploratory` | bool | true = did NOT pass every gate; shown labelled, never auto-scripted |
| `critic_notes` | str[] | critic verdict, deterministic findings, dropped packaging, failed checks; an exploratory concept's first note says why |
| `quality_checks` | `{key: {question, ok, why, source: producer\|code}}` | the 8 breakout questions: `non_expert_click, one_sentence, thumbnail_curiosity, entertaining_moment, twist_or_discovery, recordable, ending_delivers, reason_to_share`. Reasoned yes/no, never a forecast. `source: code` = the deterministic checker overruled a "yes". |
| `one_sentence_pitch` | str \| null | the critic's plain pitch to a stranger |
| `selection` | `{criterion: {level 0-2, reason}}` | labelled heuristic criteria used only to ORDER premises (not a prediction) |

Legacy fields are still filled for the gates, dossier and script stage:
`premise, demonstration, visible_result, viewer_transformation, unique_contribution,
experiment_status (always PROPOSED_EXPERIMENT), archetype, why_keep_watching, effort
(quick|moderate|heavy)`. The idea row's `title`, `hook`, `angle` (= premise sentence),
`audience`, `promise` and `alternative_titles` (other packaging titles) are set too.

## Run counters

`research_runs.counters.creative_lab` = `{lab, pool, pool_kept, seeds, critic_ran,
critic_rejected, developed, qualified, exploratory, recovery[], mechanisms{}, calls:
[{kind, seconds, fallback}], problem_map, persona, seconds}`;
`counters.creative_lab_fallback = true` when the lab's first call failed and the
older ideation ran instead.

## Feedback (consumes contract #2)

`POST /ideas/{idea_id}/creative-feedback` `{signal, note?, title?, thumbnail_index?}`
with `signal` in contract #2's list. Calls `creative_memory.record_signal(user_id,
channel_id, idea_id, signal, note=)`. Response `{recorded: bool, memory:
"recorded"|"unavailable", signal}`; `unavailable` means F's module is not installed
and the signal is only in the audit log (`idea.creative_feedback`).

## UI (for agent H)

`web/components/creative-lab/idea-artifact-card.tsx`:
`<IdeaArtifactCard idea={idea} artifact={artifact?} onFeedback?={(signal) => …} compact?={bool} />`
— `idea` needs `{id, title, hook, concept, script?}`; when `artifact` is omitted it
is derived from `idea.concept`. It posts feedback itself through
`/ideas/{id}/creative-feedback` unless `onFeedback` is given.
`<IdeaArtifactDetail idea={idea} />` renders the full artifact (checks, critic notes,
evidence ids, selection reasons).
