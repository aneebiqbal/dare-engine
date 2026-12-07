"""Regression guard: the entry animation must not collapse the teleprompter.

A completed CSS transform animation leaves a computed transform (even an
identity matrix) on its element. That element then becomes the containing
block for `position: fixed` descendants. The teleprompter renders a full-screen
`<main class="fixed inset-0">` inside the app shell's `.animate-entry` wrapper,
so a retained final transform made the wrapper the containing block and the
wrapper is `height: auto` around a fixed child - the teleprompter rendered at
zero height and the page looked blank.

These tests pin the two facts that keep that from coming back: the entry
animation does not retain a fill mode after it ends, and the teleprompter really
is a fixed full-screen surface.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _entry_rule(css: str) -> str:
    match = re.search(r"\.animate-entry\s*\{([^}]*)\}", css)
    assert match, "the .animate-entry rule is missing from globals.css"
    return match.group(1)


def test_entry_animation_does_not_keep_a_fill_mode_after_it_ends() -> None:
    rule = _entry_rule((ROOT / "web" / "app" / "globals.css").read_text())
    assert "animation:" in rule
    assert "backwards" in rule
    # `both` retains the final keyframe (transform: none -> identity matrix).
    assert "both" not in rule


def test_teleprompter_root_is_fixed_and_full_screen() -> None:
    tsx = (ROOT / "web" / "components" / "production-teleprompter.tsx").read_text()
    assert "fixed inset-0" in tsx
