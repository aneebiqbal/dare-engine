# Clipdesk — repository instructions (all harnesses)

These instructions apply to every coding agent and harness working in this
repository, not only Claude Code. `CLAUDE.md` mirrors them for Claude.

## UI work: the `clipdesk-ui` skill is enforceable

For **any** task that touches the interface — a page, a component, styling,
layout, copy on screen, animation, icons, empty states, a marketing page, or a
review of any of these — read `.claude/skills/clipdesk-ui/SKILL.md` **before**
writing or changing anything, and follow its latest version exactly.

- The skill is tracked in git even though `.claude/` is ignored, so it travels
  with the checkout. If a harness cannot resolve `.claude/`, read the file
  directly from the repository root.
- Use only the colours, type, shapes, components and motion values defined in
  the skill. Do not invent a palette, font, radius, easing or component style,
  and do not add an animation or UI library.
- Follow Parts 3–8 (v6): product thinking, creator-specific intelligence,
  implementation discipline, the mandatory pre-flight and review loop, the hard
  product rules, the populated-state mandate, the context-aware shell contract,
  the canonical generation/readiness projection, reversible feedback, safe
  recovery, the script and recording instruments, the performance and
  independent-critic gates, **the Design DNA, spatial intelligence (layout
  modes and adaptive widths), visual hierarchy, interaction and motion
  intelligence, the signature Brain visualization, and the screenshot-first
  review gate**. A page that follows the tokens but violates Parts 3–8 is not
  done.
- The reference implementation is the launch page: `web/app/landing/` and
  `web/components/landing/`. Match it; do not edit it unless the task is about
  the launch page itself.
- Work screenshot-first: capture before, change, capture after, inspect the
  images, exercise the interactions, repair, and only then report. Never claim a
  route is certified from source, a spreadsheet or an HTTP status alone.
- If the skill does not cover something, copy the nearest existing pattern and
  say so in the report instead of improvising a new style.

## Upstream licence and provenance (enforceable)

- **Clipdesk is MIT.** Never import AGPL, GPL, SSPL, EPL, CDDL or CC-BY-NC
  source, assets or binaries. Recordly and clip-agent are AGPL-3.0: behavioural
  reference only, never copy or adapt. OpenScreen Studio is AGPL-3.0.
- Reuse only allowlisted permissive upstream (see `LICENSE_ALLOWLIST`), and
  only after verifying the exact revision and licence of every file or
  dependency — a repository's top-level licence does not automatically cover
  every file.
- Record every reused or adapted component in
  `docs/mission-018/provenance/upstream-sources.json`, keep the licence texts in
  `docs/mission-018/provenance/LICENSES/`, and the notices in
  `docs/mission-018/provenance/NOTICE.md`. Do not copy vendor wallpapers, fonts,
  icons, cursors or models with unknown rights.
- Run `python scripts/check_licenses.py` before committing upstream-derived
  code. CI runs it on every push and pull request.
- Clean-room adaptations must say so and cite the behavioural reference; do not
  claim independence without evidence.

## Product rules

- Clipdesk is a creator's second brain and creative director, not a dashboard.
  Every surface answers one question and offers one next action.
- Preserve server-side authorization and tenant scope. Never move an ownership
  check into the browser.
- No placeholder functionality, fake progress, invented links or fabricated
  thumbnails. If a capability is unavailable, say so honestly.
- No new dependencies for styling, animation or icons.
- Do not commit, push or deploy unless the task authorizes it.
