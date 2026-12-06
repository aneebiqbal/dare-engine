---
name: title-validation
description: Deterministic title gate — generic packaging, sensational openers without substance, length and specificity — one reusable check for concept titles and packaging options.
---

# Title-validation skill

`title-validation` · v1.0.0 · deterministic, no model call.

Reuses the rules the ideation gates already hold every title to, as one
callable unit (D's three packaging options per idea can call it directly):

| Field | Value |
| --- | --- |
| Code | `api/app/skills/builtin.py:title_validation` (wraps `creative.GENERIC_TITLE`, `intelligence._GENERIC`, `intelligence._SENSATIONAL_ONLY`, `creative.names_subject`, `creative.title_specificity`) |
| Input | `{"titles": [str, …]}` (≤ 50) |
| Output | `{"results": [{title, passed, defects[], specificity}]}` |
| Defects | `too_short`, `too_long`, `generic_packaging`, `sensational_without_substance`, `low_specificity`, `learned_banned_phrase` |
| Tunable (bounded) | `min_specificity` 1–4 (default 2), `max_length` 50–100 (default 90), `extra_banned_phrases` ≤ 20 plain lower-case phrases ≤ 40 chars (default none) — matched as whole words, never as regex |
| Call site | read-only annotation on the concepts a research run keeps (`cache["skill_checks"]`); it never filters or rewrites a candidate |
| Benchmark | `eval/cases.jsonl`: 24 train / 12 eval hand-labelled titles (agent F, round 4 — not owner labels). Baseline eval accuracy 0.667: hype titles ("Mind-blowing…", "Insane…", "Crazy…", "Game-changing…") pass today |
| Improvement signal | the creator's explicit `too_generic` feedback on an idea whose title this skill passed |

Known limitation: specificity is a heuristic over capitalisation and verbs;
a sentence-case title naming nothing concrete can still pass.
