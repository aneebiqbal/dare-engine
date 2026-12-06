# Round 4 — agent E contract: scene scripts, scene edits, quality, claims

Owner: E (scripts.py, script_scenes.py, script_studio.py, claims.py).

## #5 Script scenes (stored on the script JSON, no migration)

`video_ideas.script` and every `video_idea_versions.script` of a scene script carry:

```jsonc
{
  "narrative": [ {"beat": "1. Hook", "narration": "<say lines joined>", "visual": "<show>", "duration_seconds": 45} ],
  "scenes": [ {
    "n": 1, "purpose": "hook|setup|first_discovery|escalation|surprise|twist|payoff",
    "label": "Hook", "duration_s": 45,
    "say": ["One of these AIs costs fifteen times more.", "Can you tell which?"],
    "show": "...", "action": "...", "camera": "...", "broll": ["..."], "edit": "...",
    "sound_cue": "...", "humor_cue": "...", "transition": "...",
    "depends_on_real_result": false, "result_placeholder": "",
    "point": "what changes for the viewer", "fact_ids": ["f1"]
  } ],
  "scenes_version": "clipdesk-scenes-1",
  "language": "en",
  "honesty_fixes": [ {"scene": 4, "line": "...", "kind": "invented_outcome|invented_reaction|fabricated_interview|invented_experience|filler|repeat", "reason": "...", "action": "removed|moved_to_result_placeholder"} ],
  "quality": { "version": "clipdesk-script-quality-1", "passed": true, "score": 88, "checks": [ {"id", "label", "ok", "detail", "scenes": [n], "blocking"} ], "stats": {...} }
}
```

* `narrative[i]` is always scene `i` (narration = `" ".join(say)`); code that only
  reads `narrative` keeps working. Claim rows keep `location: "beat:<i>"` = scene `i+1`.
* Narration never contains a result, reaction, interview or personal story the
  creator has not supplied: those lines are removed and listed in `honesty_fixes`;
  a removed result turns the scene into `depends_on_real_result: true` with a
  `result_placeholder` the creator fills after recording.
* `SCRIPT_SCENES=0` (env) restores the old beat-narration writer.

## Read the scenes (never regenerated on read)

`GET /ideas/{idea_id}/script/scenes` (viewer scope, like `GET /ideas/{id}`):

```jsonc
{ "idea_id", "version", "title", "hook", "payoff", "language", "thumbnail_concept",
  "derived": false,            // true: a pre-scene script shown as scenes derived from its beats
  "scenes": [Scene], "quality": QualityReport, "honesty_fixes": [...],
  "claims_by_scene": {"3": [{"id", "status", "sentence", "blocking", "correction", "explanation"}]},
  "studio": {"action", "label", "state": "running|done|failed", "error", "params", "result", "seconds_left"} | null }
```

## Per-scene edits (agent I's recording workspace calls these)

Both are bounded background actions (180 s, one per idea at a time, 409 while busy),
store a NEW version (old versions kept; claims re-reviewed on the new text), and report
through `GET /ideas/{id}/studio` (and `studio` above):

* `POST /ideas/{idea_id}/studio/rewrite-scene` `{scene_index: int (0-based), instruction?: str ≤ 300}`
  → rewrites that scene's `say` lines only. Result: `{version, scene, before[], after[], dropped[], depends_on_real_result, quality_score}`.
* `POST /ideas/{idea_id}/studio/simplify-scene` `{scene_index, instruction?}`
  → rewrites that scene's production directions only (one camera setup, ≤ 1 b-roll).
  Result: `{version, scene, before{}, after{}, dropped[]}`.
* `POST /ideas/{idea_id}/studio/critique-script` → the model critic (advisory, no version):
  `{overall, promise_kept, payoff_satisfying, scenes[{n, naturalness 1-5, problem, fix}], deterministic: QualityReport}`.

Response on start: `{"studio": {...state: "running"...}, "accepted": true}`.

## Inputs consumed

* #1 `channel_profile.creative_brief(channel_id)`: narration_style, humor_style,
  personality, storytelling, boundaries, dislikes, language (en / ur / mixed).
  Inferred fields are marked "a hint" in the prompt. Missing → no brief.
* #4 idea artifact on the candidate (top level or `concept`): premise_sentence,
  reason_to_watch, humor_mechanism, twist, visual_direction, viewer_payoff,
  packaging[] (the entry whose title is the idea's title, else
  `selected_packaging` index, else the first). The selected packaging's title and
  thumbnail become the opening promise, `thumbnail_concept` and
  `alternative_titles` (not left pending).
* Opening variety: the channel's recent openings (`video_ideas.script` scene 1 line 1
  or hook), read-only.

## Web

`web/components/script/` — `<SceneScript ideaId onChanged? readOnly? onlyScenes? />`
(H mounts it on the idea page; I may mount it read-only with `onlyScenes=[i]`).
