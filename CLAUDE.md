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
- Work screenshot-first: capture before, change, capture after, look at the
  images, repair, and only then report.
- If the skill does not cover something, copy the nearest existing pattern and
  say so in the report instead of improvising a new style.

This applies to every UI prompt in this repository, whether or not the prompt
mentions the skill.
