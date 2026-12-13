# Clipdesk — agent instructions

## UI work: always use the `clipdesk-ui` skill

For **any** task that touches the interface — a page, a component, styling,
layout, copy on screen, animation, icons, empty states, a marketing page, or a
review of any of these — load the skill at
`.claude/skills/clipdesk-ui/SKILL.md` **before** writing or changing anything,
and follow it exactly.

- Use only the colours, type, shapes, components and motion values defined in
  that skill. Do not invent a new palette, font, radius, easing or component
  style, and do not add an animation or UI library.
- The reference implementation is the launch page: `web/app/landing/` and
  `web/components/landing/`. Match it; do not edit it unless the task is about
  the launch page itself.
- Follow Parts 3–8 (v6) of the skill: product thinking, creator-specific
  intelligence, implementation discipline, the mandatory pre-flight and review
  loop, the hard product rules, the populated-state mandate, the context-aware
  shell contract, honest generation and readiness states, reversible feedback,
  safe recovery, the script and recording instruments, the performance and
  independent-critic gates, the Design DNA, spatial intelligence (layout modes
  and adaptive widths), visual hierarchy, interaction and motion intelligence,
  the signature Brain visualization, and the screenshot-first review gate. A
  page that follows the tokens but violates Parts 3–8 is not done.
- Work screenshot-first: capture before, change, capture after, look at the
  images, exercise the interactions, repair, and only then report. Never claim a
  route is certified from source, a spreadsheet or an HTTP status alone.
- If the skill does not cover something, copy the nearest existing pattern and
  say so in the report instead of improvising a new style.

This applies to every UI prompt in this repository, whether or not the prompt
mentions the skill. `AGENTS.md` carries the same rules for other harnesses.

## Upstream licence and provenance (enforceable)

- **Clipdesk is MIT.** Never import AGPL, GPL, SSPL, EPL, CDDL or CC-BY-NC
  source, assets or binaries. Recordly and clip-agent are AGPL-3.0: behavioural
  reference only, never copy or adapt. OpenScreen Studio is AGPL-3.0.
- Reuse only allowlisted permissive upstream (`LICENSE_ALLOWLIST`), after
  verifying the exact revision and licence of every file and dependency.
- Record every reused or adapted component in
  `docs/mission-018/provenance/upstream-sources.json`, keep licence texts in
  `docs/mission-018/provenance/LICENSES/`, and notices in
  `docs/mission-018/provenance/NOTICE.md`.
- Run `python scripts/check_licenses.py` before committing upstream-derived
  code; CI enforces it.
