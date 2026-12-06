---
name: freshness-check
description: Version-drift signal for software/tool evidence: flags records naming an older version than the newest seen in the same run.
---

# Freshness-check skill

`freshness-check` · v1 · deterministic, no model call.

A version-drift signal for software/tool topics — not a quality verdict. An
old publish date proves nothing by itself; this only compares the version
each evidence record's own title+summary names against the newest version
named anywhere else in the same run's pulled evidence. Runs at the `gap`
pipeline stage, after the final evidence set is ranked and before `qualify`.

| Field | Value |
| --- | --- |
| Code | `api/app/intelligence.py:classify_freshness(records)`, `freshness_note(freshness)` |
| Input | `list[dict]` evidence records (mutated in place: each gets `record["freshness"]`) |
| Output | `{label, current_version, outdated_records, versioned_records}`; `label` is one of `STILL_VALID`, `OUTDATED_IN_PART`, `OUTDATED_IN_CRITICAL_SECTIONS`, `INSUFFICIENT_EVIDENCE` |
| Model requirement | none |
| Timeout / budget | one pass over the evidence set already in memory; no new fetch |
| Retry policy | none needed; deterministic |
| Failure behavior | fewer than 2 version mentions across all evidence → `INSUFFICIENT_EVIDENCE`, never a guessed label |
| Fixtures | `tests/unit/test_agent_control.py::test_freshness_*` |

Rules the code enforces:

- Version numbers are extracted with a plain `vN`/`version N`/`N.N.N` regex —
  no inference from upload date, channel reputation or title tone.
- `freshness_note()` returns `None` (not an empty string) for `STILL_VALID`
  and `INSUFFICIENT_EVIDENCE` — the ideation prompt (`build_steer`/
  `steer_prompt` in `intelligence.py`) only ever sees a freshness line when
  there is something real to say, never a padded "nothing to report" line.
- The note is phrased as a candidate angle to investigate, not an assertion
  ("if a real, meaningful gap exists... that is a legitimate angle — but
  only when the evidence actually supports it") — ideation still has to do
  the work of deciding whether the gap is worth a video, this just points at
  where to look.

Not yet built: deprecated-API / removed-feature detection beyond a bare
version number (`VERSION_SPECIFIC`, `SUPERSEDED` from the original mandate
language are not distinguished from `OUTDATED_IN_PART` yet — that needs
either a curated per-topic changelog or a model call against release notes,
neither of which exists today). Extend this function, don't add a second
freshness checker.

## Executable skill (round 4)

This skill is registered in `app.skills` and executes through
`app.skills.run("freshness-check", inputs, ctx)` — input/output JSON-schema validation,
declared budget and tools, and one `skill_executions` row per call (version,
outcome, duration, model, usage). Manifest: [`skill.json`](skill.json)
(implementation pointer `app.skills.builtin:freshness_check`). Benchmark: `eval/cases.jsonl` (train/eval split).
Statistics: `GET /skills` and the Pipeline Center.

Known limitation found while building the benchmark (round 4): the version
regex only recognises a `v`/`version` prefix (`v3.6`, `version 4.2`), not a
bare `3.6` after a product name ("Blender 3.6"); such evidence counts as
unversioned. The benchmark cases use the recognised forms.
