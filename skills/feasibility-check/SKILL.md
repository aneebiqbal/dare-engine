---
name: feasibility-check
description: How hard a concept is to record by one creator in one sitting (easy, moderate or hard) with the reasons, from the creative feasibility score and the playbook effort estimate.
---

# Feasibility-check skill

`feasibility-check` · v1.0.0 · deterministic, no model call.

| Field | Value |
| --- | --- |
| Code | `api/app/skills/builtin.py:feasibility_check` → `creative.quality_scores(...)["feasibility"]` (which folds in `playbook.estimate_effort`) |
| Input | `{"candidates": [...], "creator": {...}?, "records": [...]?}` |
| Output | `{"results": [{title, score 0–4, level: easy/moderate/hard/unknown, reasons[]}]}` |
| Tunable (bounded) | `easy_min` 2–4 (default 3), `hard_max` 0–2 (default 1) |
| Call site | read-only annotation on the concepts a research run keeps |
| Benchmark | `eval/cases.jsonl` (2 train / 2 eval). Baseline: a month-long feature-film concept scores 3 and is labelled "easy" with the default `easy_min` 3 — exactly the kind of miss the improvement pipeline can fix within bounds |
| Improvement signal | the creator's explicit `too_difficult` / `easier_to_record` feedback on an idea this skill rated easy |

A concept that cannot be scored is `unknown`, never `easy`.
