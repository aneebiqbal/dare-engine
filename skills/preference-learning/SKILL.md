---
name: preference-learning
description: What one explicit feedback signal teaches — clamped feature-weight deltas and memory items carrying the reason and the idea's mechanism, format, humour and effort. Never learns from silence.
---

# Preference-learning skill

`preference-learning` · v1.0.0 · deterministic, no model call.

| Field | Value |
| --- | --- |
| Code | `api/app/skills/builtin.py:preference_learning` → `creative_memory.plan_learning` (pure); `creative_memory.record_signal` persists the result |
| Signals | `more_like_this, less_technical, funnier, more_surprising, easier_to_record, too_generic, too_difficult, different_direction, not_my_audience, liked, rejected, archived, selected_title, selected_thumbnail, script_edited, recorded, published` |
| Output | `{"deltas": {feature: ±step}, "items": [{kind, text ≤ 200, weight 0–1}], "learned": bool}` |
| Features | `mechanism:*`, `format:*` (playbook archetype), `humor:*`, `effort:*`, `tone:technical/humor/surprise/specific` |
| Tunable (bounded) | `step` 0.05–0.30 (default 0.2) |
| Bounds enforced downstream | weights clamped to [-1, 1], half-life 45 days, ≤ 60 weights, ≤ 40 items per kind, `retrieve` ≤ 12 items |
| No learning from absence | a signal with nothing to learn from (`script_edited` / `selected_thumbnail` without a note) returns `learned: false`; ideas never touched teach nothing |
| Benchmark | `eval/cases.jsonl` (4 train / 3 eval) |
